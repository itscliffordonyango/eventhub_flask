import MySQLdb
from flask import render_template, request, redirect, url_for, session, flash, current_app
from app import db, bcrypt, mysql
from app.models import User, Event

@current_app.route("/")
def home():
    user = session.get("user")
    role = session.get("role")
    events = Event.query.all()
    return render_template("index.html", user=user, role=role, events=events)

@current_app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form["role"]
        hashed_pw = bcrypt.generate_password_hash(password).decode("utf-8")

        if User.query.filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for("register"))

        new_user = User(name=name, email=email, password_hash=hashed_pw, role=role)
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for("login"))
    return render_template("register.html")

@current_app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        user = User.query.filter_by(email=email).first()

        if user and bcrypt.check_password_hash(user.password_hash, password):
            session["user"] = user.name
            session["role"] = user.role
            session["user_id"] = user.id
            return redirect(url_for("home"))
        else:
            flash("Invalid credentials", "danger")
    return render_template("login.html")

@current_app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@current_app.route('/create_event', methods=['GET', 'POST'])
def create_event():
    if request.method == 'POST':
        name = request.form['name']
        description = request.form['description']
        location = request.form['location']
        date = request.form['date']
        category = request.form['category']
        creator_id = session.get('user_id')

        cursor = mysql.connection.cursor()
        cursor.execute("""
            INSERT INTO event (name, description, location, date, category, creator_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (name, description, location, date, category, creator_id))
        mysql.connection.commit()
        cursor.close()

        flash("Event created successfully!", "success")
        return redirect(url_for('home'))

    return render_template('create_event.html')


@current_app.route('/book', methods=['GET', 'POST'])
def book_ticket():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, name FROM event")
    events = cursor.fetchall()

    if request.method == 'POST':
        # Safely get form inputs
        event_id = request.form.get('event_id')
        ticket_type = request.form.get('ticket_type')
        quantity = request.form.get('quantity')
        user_id = session['user_id']

        # Basic validation
        if not event_id or not ticket_type or not quantity:
            flash("All fields are required.", "danger")
            return render_template("booking.html", events=events)

        try:
            cursor.execute(
                "INSERT INTO ticket (user_id, event_id, ticket_type, quantity) VALUES (%s, %s, %s, %s)",
                (user_id, event_id, ticket_type, quantity)
            )
            mysql.connection.commit()
            flash("Ticket booked successfully!", "success")
            return redirect(url_for('home'))
        except Exception as err:
            error_msg = f"Booking failed: {err}"
            return render_template("booking.html", error=error_msg, events=events)

    return render_template("booking.html", events=events)
