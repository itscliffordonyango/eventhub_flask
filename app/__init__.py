import os
from uuid import uuid4

import click

from flask import Flask, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_session import Session
from flask_bcrypt import Bcrypt
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import Index, inspect, text

db = SQLAlchemy()
bcrypt = Bcrypt()
csrf = CSRFProtect()

def create_app():
    app = Flask(__name__)
    app.config.from_object('config')
    app.config.setdefault("SESSION_FILE_DIR", app.instance_path + "/sessions")
    os.makedirs(app.config["SESSION_FILE_DIR"], exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    Session(app)

    with app.app_context():
        from . import routes
        from .models import Event, Ticket, User  # Register models
        app.register_blueprint(routes.bp)
        db.create_all()
        _upgrade_ticket_inventory_schema()

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", code=403, message="You do not have access to this page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="We could not find that page."), 404

    @app.cli.command("register-pesapal-ipn")
    def register_pesapal_ipn():
        """Register EventHub's public Pesapal notification endpoint."""
        base_url = app.config.get("PUBLIC_BASE_URL", "").rstrip("/")
        if not base_url.startswith("https://"):
            raise click.ClickException("Set PUBLIC_BASE_URL to EventHub's public HTTPS address first.")
        if not app.config.get("PESAPAL_CONSUMER_KEY") or not app.config.get("PESAPAL_CONSUMER_SECRET"):
            raise click.ClickException("Set PESAPAL_CONSUMER_KEY and PESAPAL_CONSUMER_SECRET first.")
        from . import pesapal

        try:
            result = pesapal.register_ipn(f"{base_url}/payments/pesapal/ipn")
        except pesapal.PesapalError as error:
            raise click.ClickException(str(error)) from error
        ipn_id = result.get("ipn_id")
        if not ipn_id:
            raise click.ClickException("Pesapal did not return an IPN id.")
        click.echo(f"Set PESAPAL_IPN_ID={ipn_id} in the app environment.")

    return app


def _upgrade_ticket_inventory_schema():
    """Add inventory and receipt columns to databases created by older builds."""
    inspector = inspect(db.engine)
    event_columns = {column["name"] for column in inspector.get_columns("event")}
    ticket_columns = {column["name"] for column in inspector.get_columns("ticket")}
    payment_columns = {column["name"] for column in inspector.get_columns("payment")}
    added_sold_count = "tickets_sold" not in event_columns

    with db.engine.begin() as connection:
        if "ticket_capacity" not in event_columns:
            connection.execute(text(
                "ALTER TABLE event ADD COLUMN ticket_capacity INTEGER NOT NULL DEFAULT 100"
            ))
        if "ticket_price_kes" not in event_columns:
            connection.execute(text(
                "ALTER TABLE event ADD COLUMN ticket_price_kes INTEGER NOT NULL DEFAULT 0"
            ))
        if added_sold_count:
            connection.execute(text(
                "ALTER TABLE event ADD COLUMN tickets_sold INTEGER NOT NULL DEFAULT 0"
            ))
            connection.execute(text(
                "UPDATE event SET tickets_sold = "
                "(SELECT COALESCE(SUM(ticket.quantity), 0) FROM ticket "
                "WHERE ticket.event_id = event.id)"
            ))
        if "tickets_reserved" not in event_columns:
            connection.execute(text(
                "ALTER TABLE event ADD COLUMN tickets_reserved INTEGER NOT NULL DEFAULT 0"
            ))
        if "payment_id" not in ticket_columns:
            connection.execute(text(
                "ALTER TABLE ticket ADD COLUMN payment_id INTEGER"
            ))
        if "booking_reference" not in ticket_columns:
            connection.execute(text(
                "ALTER TABLE ticket ADD COLUMN booking_reference VARCHAR(32)"
            ))
        if "provider" not in payment_columns:
            connection.execute(text(
                "ALTER TABLE payment ADD COLUMN provider VARCHAR(20) NOT NULL DEFAULT 'mpesa'"
            ))
        if "provider_reference" not in payment_columns:
            connection.execute(text(
                "ALTER TABLE payment ADD COLUMN provider_reference VARCHAR(64)"
            ))
        missing_references = connection.execute(text(
            "SELECT id FROM ticket WHERE booking_reference IS NULL"
        )).scalars().all()
        for ticket_id in missing_references:
            connection.execute(
                text("UPDATE ticket SET booking_reference = :reference WHERE id = :id"),
                {"reference": uuid4().hex.upper(), "id": ticket_id},
            )

    Index(
        "ix_ticket_booking_reference",
        db.metadata.tables["ticket"].c.booking_reference,
        unique=True,
    ).create(bind=db.engine, checkfirst=True)
