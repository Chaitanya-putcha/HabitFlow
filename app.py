import os
from datetime import date, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
database_url = os.environ.get("DATABASE_URL", "sqlite:///habitflow.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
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
    max_minutes_per_day = db.Column(db.Integer, nullable=False, default=15 * 60)
    max_minutes_per_week = db.Column(db.Integer, nullable=False, default=90 * 60)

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
    default_minutes = db.Column(db.Integer, nullable=False, default=0)


class PlanEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey("activity.id"), nullable=False)
    plan_date = db.Column(db.Date, nullable=False)
    planned_minutes = db.Column(db.Integer, nullable=False)
    expected_result = db.Column(db.String(300))
    completed_minutes = db.Column(db.Integer, nullable=False, default=0)
    result_achieved = db.Column(db.Boolean, nullable=False, default=False)

    activity = db.relationship("Activity")


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.template_filter("hm")
def format_minutes(total):
    hours, minutes = divmod(int(total), 60)
    return f"{hours} h {minutes} min"


def parse_minutes(hours_text, minutes_text, allow_zero=False):
    hours = int(hours_text or 0)
    minutes = int(minutes_text or 0)
    if not (0 <= hours <= 24) or not (0 <= minutes <= 59):
        raise ValueError("Hours must be 0-24 and minutes 0-59.")
    total = hours * 60 + minutes
    if total > 24 * 60:
        raise ValueError("A day has only 24 hours.")
    if total == 0 and not allow_zero:
        raise ValueError("A task needs more than 0 minutes.")
    return total


def add_progress(item):
    item["remaining"] = max(item["planned"] - item["done"], 0)
    item["percent"] = round(item["done"] * 100 / item["planned"]) if item["planned"] else 0
    return item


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


def planned_load(user, start, end):
    # {date: planned task minutes} for every day from start to end, zero if nothing planned
    load = {start + timedelta(days=i): 0 for i in range((end - start).days + 1)}
    entries = PlanEntry.query.filter(PlanEntry.user_id == user.id,
                                     PlanEntry.plan_date >= start,
                                     PlanEntry.plan_date <= end).all()
    for entry in entries:
        load[entry.plan_date] += entry.planned_minutes
    return load


def find_warnings(user, start, end):
    load = planned_load(user, start, end)
    days = sorted(load)

    daily = []
    for day in days:
        if load[day] > user.max_minutes_per_day:
            daily.append({"date": day, "minutes": load[day],
                          "limit": user.max_minutes_per_day})

    weekly = []
    for i in range(0, len(days), 7):  # 7-day blocks starting from the range start
        block = days[i:i + 7]
        total = sum(load[d] for d in block)
        if total > user.max_minutes_per_week:
            weekly.append({"start": block[0], "end": block[-1], "minutes": total,
                           "limit": user.max_minutes_per_week})
    return daily, weekly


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


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        try:
            day_hours = int(request.form.get("day_hours", ""))
            week_hours = int(request.form.get("week_hours", ""))
        except ValueError:
            flash("Enter whole numbers of hours.")
            return redirect(url_for("settings"))

        if not (1 <= day_hours <= 24) or not (1 <= week_hours <= 168):
            flash("Daily limit must be 1-24 hours and weekly limit 1-168 hours.")
            return redirect(url_for("settings"))

        current_user.max_minutes_per_day = day_hours * 60
        current_user.max_minutes_per_week = week_hours * 60
        db.session.commit()
        flash("Limits saved.")
        return redirect(url_for("settings"))

    return render_template("settings.html",
                           day_hours=current_user.max_minutes_per_day // 60,
                           week_hours=current_user.max_minutes_per_week // 60)


@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today()
    try:
        start = date.fromisoformat(request.args.get("start", ""))
    except ValueError:
        start = today - timedelta(days=today.weekday())
    try:
        end = date.fromisoformat(request.args.get("end", ""))
    except ValueError:
        end = start + timedelta(days=6)
    if end < start:
        flash("The end date must be on or after the start date.")
        end = start

    entries = (PlanEntry.query.join(Activity)
               .filter(PlanEntry.user_id == current_user.id,
                       PlanEntry.plan_date >= start,
                       PlanEntry.plan_date <= end)
               .all())

    groups = {}
    for entry in entries:
        act = entry.activity
        group_name = act.job_label if act.category == "job" else "Well-being"
        group = groups.setdefault(group_name, {})
        task = group.setdefault(act.id, {"name": act.name, "planned": 0, "done": 0,
                                         "reached": 0, "count": 0})
        task["planned"] += entry.planned_minutes
        task["done"] += entry.completed_minutes
        task["reached"] += 1 if entry.result_achieved else 0
        task["count"] += 1

    summary = []
    for group_name in sorted(groups):
        tasks = sorted(groups[group_name].values(), key=lambda t: t["name"])
        for task in tasks:
            add_progress(task)
        group = {"name": group_name, "tasks": tasks,
                 "planned": sum(t["planned"] for t in tasks),
                 "done": sum(t["done"] for t in tasks)}
        summary.append(add_progress(group))

    overall = add_progress({"planned": sum(g["planned"] for g in summary),
                            "done": sum(g["done"] for g in summary)})

    daily_warnings, weekly_warnings = find_warnings(current_user, start, end)

    return render_template("dashboard.html", groups=summary, overall=overall,
                           start=start, end=end,
                           daily_warnings=daily_warnings, weekly_warnings=weekly_warnings)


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
            if not (0 <= hours <= 24) or not (0 <= minutes <= 59):
                flash(f"'{item.name}': hours must be 0-24 and minutes 0-59.")
                return redirect(url_for("routine"))
            new_minutes[item.id] = hours * 60 + minutes

        if sum(new_minutes.values()) > 24 * 60:
            flash("The daily routine can't add up to more than 24 hours.")
            return redirect(url_for("routine"))

        for item in items:
            item.default_minutes = new_minutes[item.id]
        db.session.commit()
        flash("Daily routine saved.")
        return redirect(url_for("routine"))

    total = sum(item.default_minutes for item in items)
    return render_template("routine.html", items=items, total=total)


@app.route("/tasks", methods=["GET", "POST"])
@login_required
def tasks():
    if request.method == "POST":
        category = request.form.get("category", "")
        name = request.form.get("name", "").strip()
        job_label = request.form.get("job_label", "").strip() or "General"

        if category not in ("job", "wellbeing") or not name:
            flash("Choose a type and enter a task name.")
            return redirect(url_for("tasks"))
        try:
            minutes = parse_minutes(request.form.get("hours"), request.form.get("mins"))
        except ValueError as error:
            flash(str(error))
            return redirect(url_for("tasks"))

        if category == "wellbeing":
            job_label = None
        db.session.add(Activity(user_id=current_user.id, name=name, category=category,
                                job_label=job_label, default_minutes=minutes))
        db.session.commit()
        flash("Task added.")
        return redirect(url_for("tasks"))

    job_tasks = (Activity.query.filter_by(user_id=current_user.id, category="job")
                 .order_by(Activity.job_label, Activity.id).all())
    wellbeing_tasks = (Activity.query.filter_by(user_id=current_user.id, category="wellbeing")
                       .order_by(Activity.id).all())
    return render_template("tasks.html", job_tasks=job_tasks, wellbeing_tasks=wellbeing_tasks)


@app.route("/plan")
@login_required
def plan():
    try:
        start = date.fromisoformat(request.args.get("start", ""))
    except ValueError:
        start = date.today()

    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        entries = (PlanEntry.query.filter_by(user_id=current_user.id, plan_date=day)
                   .order_by(PlanEntry.id).all())
        days.append({"date": day, "entries": entries,
                     "total": sum(e.planned_minutes for e in entries)})

    daily_warnings, weekly_warnings = find_warnings(current_user, start,
                                                    start + timedelta(days=6))
    over_days = {w["date"] for w in daily_warnings}

    routine_minutes = sum(item.default_minutes for item in get_daily_routine(current_user))
    activities = (Activity.query.filter(Activity.user_id == current_user.id,
                                        Activity.category != "daily")
                  .order_by(Activity.name).all())
    return render_template("plan.html", days=days, start=start,
                           prev_start=(start - timedelta(days=7)).isoformat(),
                           next_start=(start + timedelta(days=7)).isoformat(),
                           activities=activities, routine_minutes=routine_minutes,
                           daily_warnings=daily_warnings, weekly_warnings=weekly_warnings,
                           over_days=over_days)


@app.route("/plan/add", methods=["POST"])
@login_required
def plan_add():
    try:
        activity_id = int(request.form.get("activity_id", ""))
        plan_date = date.fromisoformat(request.form.get("plan_date", ""))
        minutes = parse_minutes(request.form.get("hours"), request.form.get("mins"))
    except ValueError as error:
        flash(f"Please check the task, date, and duration. {error}")
        return redirect(url_for("plan"))

    activity = Activity.query.filter_by(id=activity_id, user_id=current_user.id).first()
    if activity is None:
        flash("That task wasn't found.")
        return redirect(url_for("plan", start=plan_date.isoformat()))

    expected = request.form.get("expected_result", "").strip()[:300] or None
    db.session.add(PlanEntry(user_id=current_user.id, activity_id=activity.id,
                             plan_date=plan_date, planned_minutes=minutes,
                             expected_result=expected))
    db.session.commit()
    flash("Added to your plan.")

    # Warn right away if this task pushed the day over the limit (the task is still saved)
    day_total = planned_load(current_user, plan_date, plan_date)[plan_date]
    if day_total > current_user.max_minutes_per_day:
        flash(f"Warning: {plan_date.strftime('%d %b')} now has {format_minutes(day_total)} "
              f"of planned tasks, over your daily limit of "
              f"{format_minutes(current_user.max_minutes_per_day)}.")

    return redirect(url_for("plan", start=plan_date.isoformat()))


@app.route("/plan/<int:entry_id>/delete", methods=["POST"])
@login_required
def plan_delete(entry_id):
    entry = PlanEntry.query.filter_by(id=entry_id, user_id=current_user.id).first_or_404()
    start = request.form.get("start", "")
    db.session.delete(entry)
    db.session.commit()
    flash("Removed from your plan.")
    return redirect(url_for("plan", start=start))


@app.route("/update")
@login_required
def update_day():
    try:
        day = date.fromisoformat(request.args.get("date", ""))
    except ValueError:
        day = date.today()

    entries = (PlanEntry.query.filter_by(user_id=current_user.id, plan_date=day)
               .order_by(PlanEntry.id).all())
    return render_template("update.html", day=day, entries=entries,
                           planned_total=sum(e.planned_minutes for e in entries),
                           completed_total=sum(e.completed_minutes for e in entries),
                           prev_day=(day - timedelta(days=1)).isoformat(),
                           next_day=(day + timedelta(days=1)).isoformat())


@app.route("/update/save", methods=["POST"])
@login_required
def update_day_save():
    try:
        day = date.fromisoformat(request.form.get("date", ""))
    except ValueError:
        flash("That date isn't valid.")
        return redirect(url_for("update_day"))

    entries = PlanEntry.query.filter_by(user_id=current_user.id, plan_date=day).all()

    new_values = {}
    for entry in entries:
        try:
            minutes = parse_minutes(request.form.get(f"hours_{entry.id}"),
                                    request.form.get(f"mins_{entry.id}"),
                                    allow_zero=True)
        except ValueError as error:
            flash(f"'{entry.activity.name}': {error}")
            return redirect(url_for("update_day", date=day.isoformat()))
        reached = request.form.get(f"reached_{entry.id}") == "on"
        new_values[entry.id] = (minutes, reached)

    for entry in entries:
        entry.completed_minutes, entry.result_achieved = new_values[entry.id]
    db.session.commit()
    flash("Day updated.")
    return redirect(url_for("update_day", date=day.isoformat()))


with app.app_context():
    db.create_all()


@app.route("/health")
def health():
    return "ok", 200

if __name__ == "__main__":
    app.run(debug=True)