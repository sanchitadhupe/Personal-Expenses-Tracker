"""
modules/help.py  –  In-app Help & FAQ page (Problem 5 fix).
Provides answers to common questions so users don't need to wait for support.
"""
from flask import Blueprint, render_template

bp = Blueprint("help", __name__, url_prefix="/help")


@bp.route("/")
def index():
    return render_template("help.html", active_page="help")
