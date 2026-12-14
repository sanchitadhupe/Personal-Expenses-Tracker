"""
modules/categories.py  –  Custom Category Manager (Problem 3 fix).
Lets users add, rename, and delete their own expense categories.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from database.queries import (
    get_unique_categories, get_custom_categories,
    add_custom_category, rename_custom_category, delete_custom_category,
)

bp = Blueprint("categories", __name__, url_prefix="/categories")


@bp.before_request
def require_login():
    if not session.get("user_email"):
        flash("Please log in to access this page.", "warning")
        return redirect(url_for("auth.login"))


@bp.route("/")
def index():
    # Merge DB-driven categories from transactions + user-saved custom ones
    txn_cats    = get_unique_categories()
    custom_cats = get_custom_categories()
    # Combined unique sorted list
    all_cats = sorted(set(txn_cats + custom_cats))
    return render_template(
        "categories.html",
        all_categories=all_cats,
        custom_categories=custom_cats,
        active_page="categories",
    )


@bp.route("/add", methods=["POST"])
def add_category():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Category name cannot be empty.", "error")
        return redirect(url_for("categories.index"))
    if len(name) > 60:
        flash("Category name must be 60 characters or less.", "error")
        return redirect(url_for("categories.index"))
    added = add_custom_category(name)
    if added:
        flash(f'Category "{name}" added.', "success")
    else:
        flash(f'Category "{name}" already exists.', "warning")
    return redirect(url_for("categories.index"))


@bp.route("/rename", methods=["POST"])
def rename_category():
    old = request.form.get("old_name", "").strip()
    new = request.form.get("new_name", "").strip()
    if not old or not new:
        flash("Both old and new names are required.", "error")
        return redirect(url_for("categories.index"))
    if old == new:
        flash("New name is the same as the old name.", "warning")
        return redirect(url_for("categories.index"))
    rename_custom_category(old, new)
    flash(f'Renamed "{old}" → "{new}" (all transactions updated).', "success")
    return redirect(url_for("categories.index"))


@bp.route("/delete", methods=["POST"])
def delete_category():
    name = request.form.get("name", "").strip()
    if not name:
        flash("No category specified.", "error")
        return redirect(url_for("categories.index"))
    delete_custom_category(name)
    flash(f'Category "{name}" removed from your saved list.', "success")
    return redirect(url_for("categories.index"))
