import os
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///habitflow.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

DEFAULT_DAILY_ROUTINE = [
    ("Bathing", 30),
    ("Brushing teeth", 6),
    ("Washing face and hands", 15),
    ("Breakfast", 30),
    ("Lunch", 30),
    ("Dinner", 30),
    ("Traveling", 60),
]


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    max_minutes_per_day = db.Column(db.Integer, nullable=False, default=15*60)
    max_minutes_per_week = db.Column(db.Integer, nullable=False, default=90*60)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Activity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(20), nullable=False)  # "daily", "job", or "wellbeing"
    job_label = db.Column(db.String(100))
    default_minutes = db.Column(db.Integer, nullable=False, default=0.0)


class PlanEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey("activity.id"), nullable=False)
    plan_date = db.Column(db.Date, nullable=False)
    planned_minutes = db.Column(db.Integer, nullable=False)
    expected_result = db.Column(db.String(300))
    completed_minutes = db.Column(db.Integer, nullable=False, default=0.0)

    activity = db.relationship("Activity")


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

@app.template_filter("hm")
def format_minutes(total):
    hours, minutes = divmod(int(total), 60)
    return f"{hours} h {minutes} min"

def get_daily_routine(user):
    query = Activity.query.filter_by(user_id=user.id, category="daily").order_by(Activity.id)
    items = query.all()
    if not items:
        for name, minutes in DEFAULT_DAILY_ROUTINE:
            db.session.add(Activity(user_id=user.id, name=name, 
                                    category="daily", default_minutes=minutes))
        db.session.commit()
        items = query.all()
    return items


@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if User.query.filter_by(email=email).first():
            flash("That email is already registered.")
            return redirect(url_for("register"))

        user = User(name=name, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("dashboard"))

        flash("Wrong email or password.")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")

@app.route("/routine", methods=["GET", "POST"])
@login_required
def routine():
    items = get_daily_routine(current_user)

    if request.method == "POST":
        new_minutes = {}
        for item in items:
            try:
                hours = int(request.form.get(f"hours_{item.id}", "0") or 0)
                minutes = int(request.form.get(f"mins_{item.id}", "0") or 0)
            except ValueError:
                flash(f"'{item.name}' needs whole numbers for hours and minutes.")
                return redirect(url_for("routine"))
            if not (0<= hours <= 24) or not (0 <= minutes <= 59):
                flash(f"'{item.name}': hours must be 0-24 and minutes 0-59.")
                return redirect(url_for("routine"))
            new_minutes[item.id] = hours*60 + minutes

        for item in items:
            item.default_minutes = new_minutes[item.id]
        db.session.commit()
        flash("Daily routine saved.")
        return redirect(url_for("routine"))

    total = sum(item.default_minutes for item in items)
    return render_template("routine.html", items=items, total=total)

with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=True)