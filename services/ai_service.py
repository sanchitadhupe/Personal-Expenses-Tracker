"""
services/ai_service.py
AI integration for spending advice and predictions.

All credentials come from .env via os.getenv().
If credentials are missing the service returns a clear message instead
of crashing — the app works without AI.
We send aggregated stats (totals, averages) NOT raw transactions, so the
AI prompt stays short and no personal data is sent unnecessarily.
"""
import os
from dotenv import load_dotenv


def _get_config() -> dict:
    """Read credentials fresh from .env on every call so restarts pick up changes."""
    load_dotenv(override=True)
    return {
        "api_key":    os.getenv("WATSONX_API_KEY", ""),
        "project_id": os.getenv("WATSONX_PROJECT_ID", ""),
        "url":        os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com"),
        "model_id":   os.getenv("WATSONX_MODEL_ID", "meta-llama/llama-3-3-70b-instruct"),
    }


def _credentials_available() -> bool:
    cfg = _get_config()
    return bool(cfg["api_key"] and cfg["project_id"])


def _build_prompt(stats: dict) -> str:
    """Build a concise financial-analysis prompt from aggregated stats."""
    lines = [
        "You are a helpful personal finance advisor for an Indian household.",
        "Analyse the following monthly expense summary and provide:",
        "1. A brief spending overview (2-3 sentences).",
        "2. Top 2-3 saving opportunities.",
        "3. Any unusual patterns you notice.",
        "4. One practical tip for festival expense control.",
        "",
        "Expense Summary:",
        f"  Period        : {stats.get('period', 'Not specified')}",
        f"  Total Spent   : ₹{stats.get('grand_total', 0):,.2f}",
        f"  Daily Spend   : ₹{stats.get('daily_total', 0):,.2f}",
        f"  Festival Spend: ₹{stats.get('festival_total', 0):,.2f}",
        f"  Transactions  : {stats.get('total_count', 0)}",
        f"  Avg per Txn   : ₹{stats.get('avg_amount', 0):,.2f}",
        f"  Highest Month : {stats.get('highest_month', 'N/A')} (₹{stats.get('highest_month_amt', 0):,.2f})",
        "",
        "Top 5 Categories by Spend:",
    ]
    for cat in stats.get("top_categories", []):
        lines.append(f"  - {cat['category']}: ₹{cat['total']:,.2f}")
    lines += [
        "",
        "Essential vs Discretionary:",
        f"  Essential     : ₹{stats.get('essential_total', 0):,.2f}",
        f"  Discretionary : ₹{stats.get('discretionary_total', 0):,.2f}",
        "",
        "Keep the advice practical, friendly, and specific to Indian household expenses.",
        "Use ₹ symbol for amounts. Respond in English.",
    ]
    return "\n".join(lines)


def get_ai_advice(stats: dict) -> dict:
    """
    Call the AI service and return advice.

    Returns dict:
        { "success": bool, "advice": str, "error": str | None }
    """
    cfg = _get_config()
    api_key    = cfg["api_key"]
    project_id = cfg["project_id"]
    url        = cfg["url"]
    model_id   = cfg["model_id"]

    if not (api_key and project_id):
        return {
            "success": False,
            "advice": "",
            "error": (
                "AI credentials are not configured. "
                "Add WATSONX_API_KEY and WATSONX_PROJECT_ID to your .env file to enable AI insights."
            ),
        }

    try:
        import warnings
        from ibm_watsonx_ai import Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        credentials = Credentials(url=url, api_key=api_key)
        model = ModelInference(
            model_id=model_id,
            credentials=credentials,
            project_id=project_id,
        )

        prompt = _build_prompt(stats)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                messages = [{"role": "user", "content": prompt}]
                response = model.chat(
                    messages=messages,
                    params={"max_tokens": 600, "temperature": 0.7, "top_p": 0.9},
                )
                advice = response["choices"][0]["message"]["content"]
            except (AttributeError, KeyError, TypeError):
                advice = model.generate_text(
                    prompt=prompt,
                    params={"max_new_tokens": 600, "temperature": 0.7, "top_p": 0.9},
                )

        return {"success": True, "advice": advice, "error": None}

    except ImportError:
        return {
            "success": False,
            "advice": "",
            "error": "AI package is not installed. Run: pip install ibm-watsonx-ai",
        }
    except Exception as exc:
        raw = str(exc)
        if api_key and api_key in raw:
            raw = raw.replace(api_key, "***")

        if "not supported" in raw and "Supported models" in raw:
            import re
            m = re.search(r"Supported models: (\[.*?\])", raw)
            hint = f" Supported models for this region: {m.group(1)}" if m else ""
            friendly = (
                f"Model '{model_id}' is not available in this region ({url})."
                f"{hint} Update WATSONX_MODEL_ID in your .env file."
            )
        elif "WSCPA404PE" in raw or "not_found" in raw or "Failed to retrieve project" in raw:
            friendly = (
                "The AI Project ID was not found. "
                "Please verify WATSONX_PROJECT_ID in your .env file."
            )
        elif "401" in raw or "Unauthorized" in raw or "invalid_client" in raw:
            friendly = (
                "Authentication failed. "
                "Check that WATSONX_API_KEY in your .env file is valid."
            )
        elif "403" in raw or "Forbidden" in raw:
            friendly = (
                "Access denied. Make sure your account has AI access "
                "and the API key has the correct permissions."
            )
        elif "ConnectionError" in raw or "timeout" in raw.lower():
            friendly = (
                "Could not reach the AI service. "
                "Check your internet connection and that WATSONX_URL is correct."
            )
        else:
            friendly = raw[:300] + ("…" if len(raw) > 300 else "")

        return {
            "success": False,
            "advice": "",
            "error": friendly,
        }
