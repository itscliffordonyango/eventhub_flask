from uuid import uuid4
from datetime import datetime, timezone

from app import db

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150))
    email = db.Column(db.String(150), unique=True)
    password_hash = db.Column(db.String(200))
    role = db.Column(db.String(50))  # organizer or attendee
    events = db.relationship('Event', backref='creator', lazy=True)
    tickets = db.relationship('Ticket', backref='user', lazy=True)

class Event(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150))
    description = db.Column(db.Text, nullable=True)
    location = db.Column(db.String(150))
    date = db.Column(db.String(50))
    category = db.Column(db.String(100))
    ticket_capacity = db.Column(db.Integer, nullable=False, default=100)
    ticket_price_kes = db.Column(db.Integer, nullable=False, default=0)
    tickets_sold = db.Column(db.Integer, nullable=False, default=0)
    tickets_reserved = db.Column(db.Integer, nullable=False, default=0)
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    tickets = db.relationship('Ticket', back_populates='event', lazy=True)
    payments = db.relationship('Payment', back_populates='event', lazy=True)

    @property
    def tickets_remaining(self):
        return max(self.ticket_capacity - self.tickets_sold - self.tickets_reserved, 0)

class Ticket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    ticket_type = db.Column(db.String(50), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    booking_reference = db.Column(
        db.String(32), unique=True, nullable=False,
        default=lambda: uuid4().hex.upper(),
    )
    payment_id = db.Column(db.Integer, db.ForeignKey('payment.id'), nullable=True)
    event = db.relationship('Event', back_populates='tickets')
    payment = db.relationship('Payment', back_populates='ticket', uselist=False)


class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False)
    ticket_type = db.Column(db.String(50), nullable=False, default='General admission')
    provider = db.Column(db.String(20), nullable=False, default='mpesa')
    quantity = db.Column(db.Integer, nullable=False)
    amount_kes = db.Column(db.Integer, nullable=False)
    phone_number = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')
    merchant_request_id = db.Column(db.String(100), nullable=True)
    checkout_request_id = db.Column(db.String(100), unique=True, nullable=True)
    mpesa_receipt = db.Column(db.String(32), nullable=True)
    provider_reference = db.Column(db.String(64), nullable=True)
    result_description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    event = db.relationship('Event', back_populates='payments')
    user = db.relationship('User')
    ticket = db.relationship('Ticket', back_populates='payment', uselist=False)
