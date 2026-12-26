from datetime import date
from functools import wraps
import hmac
from io import BytesIO
import re
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    jsonify,
    send_file,
    session,
    url_for,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_, update
from email_validator import EmailNotValidError, validate_email
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app import bcrypt, csrf, db
from app.models import Event, Payment, Ticket, User
from app import mpesa, pesapal

bp = Blueprint("main", __name__)


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("main.login", next=request.path))
        return view(**kwargs)

    return wrapped_view


def role_required(role):
    def decorate(view):
        @wraps(view)
        @login_required
        def wrapped_view(**kwargs):
            if session.get("role") != role:
                abort(403)
            return view(**kwargs)

        return wrapped_view

    return decorate


def normalize_kenyan_phone(value):
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in {"1", "7"}:
        digits = "254" + digits
    if not re.fullmatch(r"254[17]\d{8}", digits):
        return None
    return digits


@bp.route("/")
def home():
    today = date.today().isoformat()
    search = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "").strip()[:100]
    query = Event.query.filter(Event.date >= today)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Event.name.ilike(pattern),
                Event.description.ilike(pattern),
                Event.location.ilike(pattern),
                Event.category.ilike(pattern),
            )
        )
    if category:
        query = query.filter(Event.category == category)
    events = query.order_by(Event.date.asc(), Event.id.desc()).all()
    categories = [row[0] for row in db.session.query(Event.category)
                  .filter(Event.date >= today).distinct().order_by(Event.category).all()]
    return render_template(
        "index.html", events=events, categories=categories,
        search=search, selected_category=category,
    )


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "attendee")

        if not name or len(name) > 150 or not email or len(email) > 150:
            flash("Enter a name and email address within the allowed length.", "danger")
        elif not 8 <= len(password) <= 72:
            flash("Use a password between 8 and 72 characters.", "danger")
        elif role not in {"attendee", "organizer"}:
            flash("Choose a valid account type.", "danger")
        else:
            try:
                email = validate_email(email, check_deliverability=False).normalized
            except EmailNotValidError:
                flash("Enter a valid email address.", "danger")
            else:
                if User.query.filter_by(email=email).first():
                    flash("That email address is already registered.", "danger")
                else:
                    user = User(
                        name=name,
                        email=email,
                        password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
                        role=role,
                    )
                    db.session.add(user)
                    try:
                        db.session.commit()
                    except IntegrityError:
                        db.session.rollback()
                        flash("That email address is already registered.", "danger")
                    else:
                        flash("Account created. You can now log in.", "success")
                        return redirect(url_for("main.login"))

    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        if user and bcrypt.check_password_hash(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            session["user"] = user.name
            session["role"] = user.role
            destination = request.args.get("next")
            if (
                not destination
                or not destination.startswith("/")
                or destination.startswith("//")
                or "\\" in destination
                or urlsplit(destination).netloc
            ):
                destination = url_for("main.home")
            return redirect(destination)

        flash("Email or password was not recognized.", "danger")

    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("main.home"))


@bp.route("/events/create", methods=["GET", "POST"])
@role_required("organizer")
def create_event():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        event_date = request.form.get("date", "").strip()
        category = request.form.get("category", "").strip()
        ticket_capacity = request.form.get("ticket_capacity", type=int)
        ticket_price_kes = request.form.get("ticket_price_kes", type=int)

        try:
            parsed_date = date.fromisoformat(event_date)
        except ValueError:
            flash("Choose a valid event date.", "danger")
        else:
            if parsed_date < date.today():
                flash("Event date must be today or later.", "danger")
            elif not all((name, location, category)):
                flash("Event name, location, and category are required.", "danger")
            elif len(name) > 150 or len(location) > 150 or len(category) > 100:
                flash("One or more event fields are too long.", "danger")
            elif len(description) > 5000:
                flash("Event description must be 5,000 characters or fewer.", "danger")
            elif ticket_capacity is None or not 1 <= ticket_capacity <= 100000:
                flash("Ticket capacity must be between 1 and 100,000.", "danger")
            elif ticket_price_kes is None or not 0 <= ticket_price_kes <= 250000:
                flash("Ticket price must be between KES 0 and KES 250,000.", "danger")
            else:
                event = Event(
                    name=name,
                    description=description or None,
                    location=location,
                    date=event_date,
                    category=category,
                    ticket_capacity=ticket_capacity,
                    ticket_price_kes=ticket_price_kes,
                    creator_id=session["user_id"],
                )
                db.session.add(event)
                db.session.commit()
                flash("Event created successfully.", "success")
                return redirect(url_for("main.home"))

    return render_template("create_event.html", today=date.today().isoformat())


@bp.route("/my-events")
@role_required("organizer")
def my_events():
    events = (
        Event.query.filter_by(creator_id=session["user_id"])
        .order_by(Event.date.asc(), Event.id.desc())
        .all()
    )
    return render_template("my_events.html", events=events)


@bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@role_required("organizer")
def edit_event(event_id):
    event = Event.query.filter_by(
        id=event_id, creator_id=session["user_id"]
    ).first_or_404()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        event_date = request.form.get("date", "").strip()
        category = request.form.get("category", "").strip()
        ticket_capacity = request.form.get("ticket_capacity", type=int)
        ticket_price_kes = request.form.get("ticket_price_kes", type=int)
        try:
            parsed_date = date.fromisoformat(event_date)
        except ValueError:
            flash("Choose a valid event date.", "danger")
        else:
            if parsed_date < date.today():
                flash("Event date must be today or later.", "danger")
            elif not all((name, location, category)):
                flash("Event name, location, and category are required.", "danger")
            elif len(name) > 150 or len(location) > 150 or len(category) > 100:
                flash("One or more event fields are too long.", "danger")
            elif len(description) > 5000:
                flash("Event description must be 5,000 characters or fewer.", "danger")
            elif ticket_capacity is None or not event.tickets_sold + event.tickets_reserved <= ticket_capacity <= 100000:
                flash(
                    f"Capacity must be at least {event.tickets_sold + event.tickets_reserved} tickets and no more than 100,000.",
                    "danger",
                )
            elif ticket_price_kes is None or not 0 <= ticket_price_kes <= 250000:
                flash("Ticket price must be between KES 0 and KES 250,000.", "danger")
            else:
                event.name = name
                event.description = description or None
                event.location = location
                event.date = event_date
                event.category = category
                event.ticket_capacity = ticket_capacity
                event.ticket_price_kes = ticket_price_kes
                db.session.commit()
                flash("Event updated successfully.", "success")
                return redirect(url_for("main.my_events"))

    return render_template("edit_event.html", event=event, today=date.today().isoformat())


@bp.route("/events/<int:event_id>/delete", methods=["POST"])
@role_required("organizer")
def delete_event(event_id):
    event = Event.query.filter_by(
        id=event_id, creator_id=session["user_id"]
    ).first_or_404()
    active_payment = Payment.query.filter(
        Payment.event_id == event.id,
        Payment.status.in_(("pending", "review")),
    ).first()
    if event.tickets or active_payment:
        flash("This event has bookings or a payment in progress and cannot be deleted.", "warning")
    else:
        db.session.delete(event)
        db.session.commit()
        flash("Event deleted.", "success")
    return redirect(url_for("main.my_events"))


@bp.route("/book", methods=["GET", "POST"])
@role_required("attendee")
def book_ticket():
    today = date.today().isoformat()
    events = Event.query.filter(Event.date >= today).order_by(Event.date.asc()).all()
    if request.method == "POST":
        event_id = request.form.get("event_id", type=int)
        ticket_type = request.form.get("ticket_type", "").strip()
        quantity = request.form.get("quantity", type=int)
        payment_method = request.form.get("payment_method", "mpesa")
        phone_number = normalize_kenyan_phone(request.form.get("phone_number"))
        event = db.session.get(Event, event_id) if event_id else None
        if event and event.date < today:
            event = None

        if event is None:
            flash("Choose an event that is still available.", "danger")
        elif not ticket_type or len(ticket_type) > 50:
            flash("Enter a ticket type (up to 50 characters).", "danger")
        elif quantity is None or not 1 <= quantity <= 20:
            flash("Ticket quantity must be between 1 and 20.", "danger")
        elif event.ticket_price_kes * quantity > 250000:
            flash("This checkout exceeds the KES 250,000 per-transaction limit.", "danger")
        elif payment_method not in {"mpesa", "pesapal"}:
            flash("Choose a supported payment method.", "danger")
        elif event.ticket_price_kes > 0 and payment_method == "mpesa" and not mpesa.is_configured():
            flash("M-Pesa checkout is not configured yet. Please contact the event organizer.", "danger")
        elif event.ticket_price_kes > 0 and payment_method == "pesapal" and not pesapal.is_configured():
            flash("Card checkout is not configured yet. Please contact the event organizer.", "danger")
        elif event.ticket_price_kes > 0 and payment_method == "mpesa" and phone_number is None:
            flash("Enter a valid Kenyan M-Pesa number, such as 0712345678.", "danger")
        else:
            is_paid = event.ticket_price_kes > 0
            inventory_field = Event.tickets_reserved if is_paid else Event.tickets_sold
            inventory_update = db.session.execute(
                update(Event)
                .where(
                    Event.id == event.id,
                    Event.date >= today,
                    Event.tickets_sold + Event.tickets_reserved + quantity <= Event.ticket_capacity,
                )
                .values({inventory_field: inventory_field + quantity})
                .execution_options(synchronize_session=False)
            )
            if inventory_update.rowcount != 1:
                db.session.rollback()
                flash("That event does not have enough tickets remaining.", "danger")
            elif is_paid:
                payment = Payment(
                    user_id=session["user_id"],
                    event_id=event.id,
                    ticket_type=ticket_type,
                    provider=payment_method,
                    quantity=quantity,
                    amount_kes=event.ticket_price_kes * quantity,
                    phone_number=phone_number or "",
                    status="pending",
                )
                db.session.add(payment)
                db.session.commit()
                payment.merchant_request_id = f"EVENTHUB-{payment.id}"
                db.session.commit()
                try:
                    if payment_method == "mpesa":
                        result = mpesa.start_stk_push(payment, event.name)
                        tracking_id = result["CheckoutRequestID"]
                        payment.merchant_request_id = result.get("MerchantRequestID")
                        redirect_url = None
                    else:
                        public_base_url = current_app.config["PUBLIC_BASE_URL"].rstrip("/")
                        callback_url = public_base_url + url_for("main.pesapal_return")
                        result = pesapal.submit_order(
                            payment,
                            event,
                            db.session.get(User, session["user_id"]),
                            callback_url,
                        )
                        tracking_id = result["order_tracking_id"]
                        redirect_url = result["redirect_url"]
                except (mpesa.MpesaError, pesapal.PesapalError) as error:
                    db.session.refresh(payment)
                    payment.result_description = str(error)[:255]
                    if not error.uncertain:
                        payment.status = "failed"
                        db.session.execute(
                            update(Event)
                            .where(Event.id == event.id)
                            .values(tickets_reserved=Event.tickets_reserved - quantity)
                        )
                    db.session.commit()
                    if error.uncertain:
                        flash("The payment provider has not confirmed the request. Check this booking’s status before trying again.", "warning")
                        return redirect(url_for("main.payment_status", payment_id=payment.id))
                    flash(f"{payment_method.title()} did not accept the checkout request. No payment was made.", "danger")
                    return render_template(
                        "booking.html",
                        events=events,
                        mpesa_available=mpesa.is_configured(),
                        card_available=pesapal.is_configured(),
                    )
                payment.checkout_request_id = tracking_id
                db.session.commit()
                if redirect_url:
                    return redirect(redirect_url)
                return redirect(url_for("main.payment_status", payment_id=payment.id))
            else:
                ticket = Ticket(
                    user_id=session["user_id"],
                    event_id=event.id,
                    ticket_type=ticket_type,
                    quantity=quantity,
                    payment_id=None,
                )
                db.session.add(ticket)
                db.session.commit()
                return redirect(url_for("main.ticket_confirmation", ticket_id=ticket.id))

    return render_template(
        "booking.html",
        events=events,
        mpesa_available=mpesa.is_configured(),
        card_available=pesapal.is_configured(),
    )


@bp.route("/my-tickets")
@role_required("attendee")
def my_tickets():
    tickets = (
        Ticket.query.join(Event, Ticket.event_id == Event.id)
        .filter(Ticket.user_id == session["user_id"])
        .order_by(Event.date.asc(), Ticket.id.desc())
        .all()
    )
    payment_orders = (
        Payment.query.filter_by(user_id=session["user_id"])
        .order_by(Payment.created_at.desc())
        .limit(10)
        .all()
    )
    return render_template(
        "my_tickets.html", tickets=tickets, payment_orders=payment_orders
    )


def _apply_pesapal_status(payment, result):
    try:
        status_code = int(result.get("status_code", 0))
    except (TypeError, ValueError):
        return

    if status_code == 1 and payment.status == "pending":
        valid = (
            result.get("currency") == "KES"
            and result.get("merchant_reference") == payment.merchant_request_id
            and result.get("order_tracking_id") == payment.checkout_request_id
        )
        try:
            valid = valid and int(float(result.get("amount"))) == payment.amount_kes
        except (TypeError, ValueError):
            valid = False
        if not valid:
            payment.status = "review"
            payment.result_description = "Pesapal reported payment, but the order details did not match."
            db.session.commit()
            return

        paid_update = db.session.execute(
            update(Payment)
            .where(Payment.id == payment.id, Payment.status == "pending")
            .values(
                status="paid",
                provider_reference=result.get("confirmation_code"),
                result_description=result.get("description"),
            )
        )
        if paid_update.rowcount != 1:
            db.session.rollback()
            return
        inventory_update = db.session.execute(
            update(Event)
            .where(Event.id == payment.event_id, Event.tickets_reserved >= payment.quantity)
            .values(
                tickets_reserved=Event.tickets_reserved - payment.quantity,
                tickets_sold=Event.tickets_sold + payment.quantity,
            )
        )
        if inventory_update.rowcount == 1:
            db.session.add(Ticket(
                user_id=payment.user_id,
                event_id=payment.event_id,
                ticket_type=payment.ticket_type,
                quantity=payment.quantity,
                payment_id=payment.id,
            ))
        else:
            payment.status = "review"
            payment.result_description = "Payment succeeded but reserved inventory could not be finalized."
        db.session.commit()
        return

    if status_code == 2 and payment.status == "pending":
        failed_update = db.session.execute(
            update(Payment)
            .where(Payment.id == payment.id, Payment.status == "pending")
            .values(
                status="failed",
                result_description=str(result.get("description") or "Payment failed.")[:255],
            )
        )
        if failed_update.rowcount == 1:
            db.session.execute(
                update(Event)
                .where(Event.id == payment.event_id)
                .values(tickets_reserved=Event.tickets_reserved - payment.quantity)
            )
            db.session.commit()
        else:
            db.session.rollback()
        return

    if status_code == 3 and payment.status == "paid":
        payment.status = "reversed"
        if payment.ticket:
            db.session.delete(payment.ticket)
        db.session.execute(
            update(Event)
            .where(Event.id == payment.event_id, Event.tickets_sold >= payment.quantity)
            .values(tickets_sold=Event.tickets_sold - payment.quantity)
        )
        payment.result_description = "Pesapal reported this payment was reversed."
        db.session.commit()


@bp.route("/my-tickets/<int:ticket_id>")
@role_required("attendee")
def ticket_confirmation(ticket_id):
    ticket = Ticket.query.filter_by(
        id=ticket_id, user_id=session["user_id"]
    ).first_or_404()
    return render_template("ticket_confirmation.html", ticket=ticket)


@bp.route("/my-tickets/<int:ticket_id>/download")
@role_required("attendee")
def download_ticket(ticket_id):
    ticket = Ticket.query.filter_by(
        id=ticket_id, user_id=session["user_id"]
    ).first_or_404()
    pdf = BytesIO()
    page = canvas.Canvas(pdf, pagesize=letter)
    page.setTitle(f"EventHub ticket {ticket.booking_reference}")
    page.setFont("Helvetica-Bold", 22)
    page.drawString(54, 744, "EventHub ticket confirmation")
    page.setFont("Helvetica", 12)
    fields = (
        ("Booking reference", ticket.booking_reference),
        ("Attendee", ticket.user.name),
        ("Event", ticket.event.name),
        ("Date", ticket.event.date),
        ("Location", ticket.event.location),
        ("Ticket type", ticket.ticket_type),
        ("Quantity", str(ticket.quantity)),
        (
            "Payment",
            f"KES {ticket.payment.amount_kes} paid via "
            f"{'M-Pesa' if ticket.payment.provider == 'mpesa' else 'card'}"
            if ticket.payment and ticket.payment.status == "paid"
            else "Free booking",
        ),
        (
            "Payment receipt",
            ticket.payment.mpesa_receipt
            if ticket.payment.provider == "mpesa"
            else ticket.payment.provider_reference,
        )
        if ticket.payment
        and (ticket.payment.mpesa_receipt or ticket.payment.provider_reference)
        else ("Status", "Booking confirmed"),
    )
    y = 690
    for label, value in fields:
        page.setFont("Helvetica-Bold", 11)
        page.drawString(54, y, f"{label}:")
        page.setFont("Helvetica", 11)
        page.drawString(170, y, str(value)[:90])
        y -= 28
    page.setFont("Helvetica-Oblique", 9)
    page.drawString(54, 72, "Present this confirmation to the event organizer.")
    page.save()
    pdf.seek(0)
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"eventhub-{ticket.booking_reference}.pdf",
    )


@bp.route("/payments/<int:payment_id>")
@role_required("attendee")
def payment_status(payment_id):
    payment = Payment.query.filter_by(
        id=payment_id, user_id=session["user_id"]
    ).first_or_404()
    if (
        payment.provider == "pesapal"
        and payment.status == "pending"
        and payment.checkout_request_id
    ):
        try:
            result = pesapal.get_transaction_status(payment.checkout_request_id)
            _apply_pesapal_status(payment, result)
            db.session.refresh(payment)
        except pesapal.PesapalError as error:
            current_app.logger.warning("Pesapal status check failed for payment %s: %s", payment.id, error)
    return render_template("payment_status.html", payment=payment)


def _process_pesapal_notification(order_tracking_id, merchant_reference=None):
    payment = Payment.query.filter_by(
        provider="pesapal", checkout_request_id=order_tracking_id
    ).first()
    if payment is None and merchant_reference:
        payment = Payment.query.filter_by(
            provider="pesapal", merchant_request_id=merchant_reference
        ).first()
    if not payment or (
        merchant_reference and merchant_reference != payment.merchant_request_id
    ):
        return payment
    try:
        result = pesapal.get_transaction_status(order_tracking_id)
        if (
            not payment.checkout_request_id
            and result.get("order_tracking_id") == order_tracking_id
            and result.get("merchant_reference") == payment.merchant_request_id
        ):
            payment.checkout_request_id = order_tracking_id
            db.session.commit()
        _apply_pesapal_status(payment, result)
    except pesapal.PesapalError as error:
        current_app.logger.warning("Pesapal notification check failed for payment %s: %s", payment.id, error)
    return payment


@bp.route("/payments/pesapal/return")
def pesapal_return():
    tracking_id = request.args.get("OrderTrackingId", "")
    merchant_reference = request.args.get("OrderMerchantReference", "")
    payment = _process_pesapal_notification(tracking_id, merchant_reference)
    if not payment:
        flash("We could not match the Pesapal payment to an EventHub order.", "warning")
        return redirect(url_for("main.my_tickets"))
    return redirect(url_for("main.payment_status", payment_id=payment.id))


@bp.route("/payments/pesapal/ipn")
def pesapal_ipn():
    tracking_id = request.args.get("OrderTrackingId", "")
    merchant_reference = request.args.get("OrderMerchantReference", "")
    _process_pesapal_notification(tracking_id, merchant_reference)
    return "OK", 200


@bp.route("/payments/mpesa/callback/<callback_token>", methods=["POST"])
@csrf.exempt
def mpesa_callback(callback_token):
    expected_token = current_app.config.get("MPESA_CALLBACK_TOKEN", "")
    if not expected_token or not hmac.compare_digest(callback_token, expected_token):
        abort(404)

    callback = request.get_json(silent=True) or {}
    if not isinstance(callback, dict):
        return jsonify(ResultCode=0, ResultDesc="Callback received")
    body = callback.get("Body", {})
    stk_result = body.get("stkCallback", {}) if isinstance(body, dict) else {}
    if not isinstance(stk_result, dict):
        return jsonify(ResultCode=0, ResultDesc="Callback received")
    checkout_id = stk_result.get("CheckoutRequestID")
    result_code = stk_result.get("ResultCode")
    metadata_items = (
        stk_result.get("CallbackMetadata", {}).get("Item", [])
        if isinstance(stk_result.get("CallbackMetadata"), dict)
        else []
    )
    metadata = {
        item.get("Name"): item.get("Value")
        for item in metadata_items
        if isinstance(item, dict) and item.get("Name")
    }

    payment = None
    if checkout_id:
        payment = Payment.query.filter_by(checkout_request_id=checkout_id).first()
    merchant_request_id = stk_result.get("MerchantRequestID")
    if payment is None and merchant_request_id:
        payment = Payment.query.filter_by(merchant_request_id=merchant_request_id).first()
    if payment is None:
        account_reference = str(metadata.get("AccountReference", ""))
        if account_reference.startswith("EH"):
            try:
                payment_id = int(account_reference[2:])
            except ValueError:
                payment_id = None
            if payment_id:
                payment = db.session.get(Payment, payment_id)
    if payment is None or payment.status != "pending":
        return jsonify(ResultCode=0, ResultDesc="Callback received")

    success_code = result_code in (0, "0")
    receipt = metadata.get("MpesaReceiptNumber")
    amount = metadata.get("Amount")
    successful = False
    needs_review = False
    if success_code:
        try:
            callback_phone = metadata.get("PhoneNumber")
            phone_matches = (
                callback_phone is None
                or normalize_kenyan_phone(str(callback_phone)) == payment.phone_number
            )
            successful = (
                bool(receipt)
                and int(float(amount)) == payment.amount_kes
                and phone_matches
            )
        except (TypeError, ValueError):
            successful = False
        needs_review = not successful

    new_status = "paid" if successful else "review" if needs_review else "failed"
    status_update = db.session.execute(
        update(Payment)
        .where(Payment.id == payment.id, Payment.status == "pending")
        .values(
            status=new_status,
            mpesa_receipt=str(receipt)[:32] if receipt else None,
            result_description=str(stk_result.get("ResultDesc", ""))[:255],
        )
    )
    if status_update.rowcount != 1:
        db.session.rollback()
        return jsonify(ResultCode=0, ResultDesc="Callback already processed")

    if successful:
        inventory_update = db.session.execute(
            update(Event)
            .where(
                Event.id == payment.event_id,
                Event.tickets_reserved >= payment.quantity,
            )
            .values(
                tickets_reserved=Event.tickets_reserved - payment.quantity,
                tickets_sold=Event.tickets_sold + payment.quantity,
            )
        )
        if inventory_update.rowcount == 1:
            ticket = Ticket(
                user_id=payment.user_id,
                event_id=payment.event_id,
                quantity=payment.quantity,
                ticket_type=payment.ticket_type,
                payment_id=payment.id,
            )
            db.session.add(ticket)
        else:
            payment.status = "review"
            payment.result_description = "Payment succeeded but reserved inventory could not be finalized."
    elif not needs_review:
        db.session.execute(
            update(Event)
            .where(Event.id == payment.event_id)
            .values(tickets_reserved=Event.tickets_reserved - payment.quantity)
        )

    db.session.commit()
    return jsonify(ResultCode=0, ResultDesc="Callback processed")
