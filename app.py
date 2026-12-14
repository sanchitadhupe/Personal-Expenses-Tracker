"""
app.py — Personal Expense Tracker (Flask)
Entry point: creates the Flask app, wires blueprints, initialises the DB,
imports the sample Excel data on first run, and starts the SMS scheduler.
"""
import os
from flask import Flask, redirect, url_for
from dotenv import load_dotenv

load_dotenv(override=True)


def create_app():
    app = Flask(__name__, static_folder="static", template_folder="templates")

    # ── Configuration ─────────────────────────────────────────────────────────
    # Use a random key in dev (no .env key set) so sessions don't persist across restarts.
    import secrets as _secrets
    app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY") or _secrets.token_hex(32)
    app.config["DATABASE"]   = os.path.join(app.instance_path, "expenses.db")
    app.config["DEBUG"]      = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    os.makedirs(app.instance_path, exist_ok=True)

    # ── Database ──────────────────────────────────────────────────────────────
    from database.db_manager import register_db, init_db
    register_db(app)

    with app.app_context():
        init_db()   # create tables (including SMS tables) if they don't exist

        # Import sample Excel data on first run (skips duplicates automatically)
        from services.data_loader import load_excel_to_db
        result = load_excel_to_db()
        if result["inserted"] > 0:
            app.logger.info(
                f"Sample data imported: {result['inserted']} rows inserted, "
                f"{result['skipped']} skipped."
            )
        if result["errors"]:
            for e in result["errors"][:3]:
                app.logger.warning(f"Import warning: {e}")

    # ── Blueprints ────────────────────────────────────────────────────────────
    from modules.auth               import bp as auth_bp
    from modules.dashboard          import bp as dashboard_bp
    from modules.expense_management import bp as expenses_bp
    from modules.daily_analysis     import bp as daily_bp
    from modules.festival_analysis  import bp as festival_bp
    from modules.budget_planner     import bp as budget_bp
    from modules.ai_advisor         import bp as ai_bp
    from modules.import_export      import bp as io_bp
    from modules.sms_notifications  import bp as sms_bp
    from modules.profile            import bp as profile_bp
    from modules.spending_goals     import bp as goals_bp
    from modules.predictions        import bp as predictions_bp
    from modules.categories         import bp as categories_bp
    from modules.help               import bp as help_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(expenses_bp)
    app.register_blueprint(daily_bp)
    app.register_blueprint(festival_bp)
    app.register_blueprint(budget_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(io_bp)
    app.register_blueprint(sms_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(goals_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(categories_bp)
    app.register_blueprint(help_bp)

    @app.route("/")
    def root():
        return redirect(url_for("dashboard.index"))

    # ── SMS Scheduler (APScheduler) ───────────────────────────────────────────
    _start_scheduler(app)

    return app


def _start_scheduler(app: Flask):
    """
    Start the background SMS notification scheduler.
    Runs every hour and fires all 7 notification checks.
    Only starts once — safe in Flask's reloader mode.
    """
    import os
    # In debug mode Flask starts two processes; only run scheduler in the main one
    if app.config["DEBUG"] and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return

    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        from services.notification_engine import run_all_alerts

        scheduler = BackgroundScheduler(timezone="Asia/Kolkata")

        # Run all alert checks every hour
        scheduler.add_job(
            func=lambda: app.app_context().__enter__() or run_all_alerts(),  # type: ignore
            trigger=CronTrigger(minute=0),   # top of every hour
            id="sms_alerts_hourly",
            replace_existing=True,
        )

        from services.notification_engine import send_daily_summaries

        # Wrap in app context properly
        def _run_with_context():
            with app.app_context():
                run_all_alerts()

        def _run_daily_summary():
            with app.app_context():
                send_daily_summaries()

        scheduler.remove_all_jobs()

        # All alerts except daily summary — run every hour
        scheduler.add_job(
            func=_run_with_context,
            trigger=CronTrigger(minute=0),
            id="sms_alerts_hourly",
            replace_existing=True,
        )

        # Daily summary — runs only at 9 PM IST
        scheduler.add_job(
            func=_run_daily_summary,
            trigger=CronTrigger(hour=21, minute=0),   # 9:00 PM IST
            id="daily_summary_9pm",
            replace_existing=True,
        )

        scheduler.start()
        app.logger.info("SMS notification scheduler started (runs hourly).")

        # Shut down cleanly when Flask exits
        import atexit
        atexit.register(lambda: scheduler.shutdown(wait=False))

    except Exception as exc:
        # Scheduler failure must NEVER crash the app
        app.logger.warning(f"SMS scheduler could not start: {exc}")


# Create Flask application for Vercel
app = create_app()

# Run locally when executing app.py directly
if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True, port=5000)
