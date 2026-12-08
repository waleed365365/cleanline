"""CleanLine - demo server.

Run:   ./run.sh                 (or: pip install -r requirements.txt && python app.py)
       then open http://localhost:5050
"""
import os

from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

from guard import roi, scoring
from guard.categories import CATEGORIES
from guard.classifier import try_live
from guard.mock_data import DEMO_DAYS, DEMO_NUMBER_ID, EPOCH
from guard.pool import Pool
from guard.stream import stream

OPERATOR = "Demo Operator"        # fictional: no real operator branding
app = Flask(__name__, static_folder="static", static_url_path="/static")
pool = Pool()


def _day():
    try:
        return max(0, min(DEMO_DAYS, int(float(request.args.get("day", 0)))))
    except ValueError:
        return 0


def _known(number_id):
    return number_id in pool.by_id


@app.after_request
def no_cache(resp):
    if request.path.startswith("/api/") or request.path.endswith((".js", ".css", ".html")) or request.path in ("/", "/shop", "/analysis"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/")
@app.get("/analysis")
def dashboard():
    return send_from_directory("static", "index.html")


@app.get("/shop")
def shop_page():
    return send_from_directory("static", "shop.html")


@app.get("/api/config")
def config():
    return jsonify({"categories": CATEGORIES, "demo_days": DEMO_DAYS, "demo_number": DEMO_NUMBER_ID,
                    "operator": OPERATOR, "epoch": EPOCH.date().isoformat(), "pool_size": len(pool.numbers),
                    "thresholds": {"green_below": scoring.GREEN_BELOW, "red_from": scoring.RED_FROM,
                                   "base_quarantine_days": scoring.BASE_QUARANTINE_DAYS,
                                   "base_quiet_days": scoring.BASE_QUIET_DAYS,
                                   "fixed_rule_days": scoring.FIXED_RULE_DAYS, "half_life": scoring.HALF_LIFE},
                    "roi": {"cases": roi.CASES, "inputs": [{"key": k, "label": l, "source": s} for k, l, s in roi.INPUTS],
                            "swap_cost": roi.SWAP_COST_SAR, "build_cost": roi.BUILD_COST_SAR,
                            "run_cost": roi.RUN_COST_SAR, "table": roi.table()},
                    "engine": pool.engine_info()})


@app.get("/api/pool")
def api_pool():
    return jsonify({**pool.pool(_day()), "engine": pool.engine_info()})


@app.get("/api/number/<number_id>")
def api_number(number_id):
    if not _known(number_id):
        return jsonify({"error": "unknown number"}), 404
    return jsonify(pool.detail(number_id, _day()))


@app.post("/api/number/<number_id>/ai")
def api_number_ai(number_id):
    """Claude jobs 2 and 3: explain the score and write the notices (offline templates as fallback)."""
    if not _known(number_id):
        return jsonify({"error": "unknown number"}), 404
    return jsonify({**pool.ai_number(number_id, _day()), "engine_info": pool.engine_info()})


@app.post("/api/number/<number_id>/notify")
def api_notify(number_id):
    if not _known(number_id):
        return jsonify({"error": "unknown number"}), 404
    return jsonify({"notified_day": pool.notify(number_id, _day())})


@app.post("/api/number/<number_id>/approve")
def api_approve(number_id):
    if not _known(number_id):
        return jsonify({"error": "unknown number"}), 404
    pool.approve(number_id)
    return jsonify({"ok": True})


@app.post("/api/auto_notify")
def api_auto():
    on = bool((request.get_json(silent=True) or {}).get("on"))
    pool.set_auto(on, _day())
    return jsonify({"auto_notify": on})


@app.post("/api/reset")
def api_reset():
    pool.reset()
    return jsonify({"ok": True})


@app.get("/api/shop")
def api_shop():
    return jsonify(pool.shop(_day()))


@app.post("/api/try")
def api_try():
    b = request.get_json(silent=True) or {}
    sender = (b.get("sender") or "").strip() or "Unknown"
    return jsonify(try_live(pool.claude, sender, b.get("sender_type", "alphanumeric"),
                            int(b.get("sms") or 0), int(b.get("calls") or 0)))


@app.get("/api/analytics")
def api_analytics():
    return jsonify({**pool.analytics(_day()), "engine": pool.engine_info()})


@app.get("/api/simulation")
def api_simulation():
    return jsonify(pool.simulation())


@app.post("/api/insight")
def api_insight():
    """Claude job 4: the pool analyst. Sends aggregates only."""
    return jsonify({**pool.insight(_day()), "engine_info": pool.engine_info()})


@app.post("/api/chat")
def api_chat():
    """Analyst chat: {question, number_id?, history?} + ?day= -> {answer, engine}. Metadata only."""
    b = request.get_json(silent=True) or {}
    question = str(b.get("question") or "").strip()
    if not question:
        return jsonify({"error": "question is required"}), 400
    number_id = b.get("number_id") if _known(b.get("number_id")) else None
    history = b.get("history") if isinstance(b.get("history"), list) else []
    return jsonify({**pool.chat(question, _day(), number_id, history, dry=bool(b.get("dry"))),
                    "engine_info": pool.engine_info()})


@app.get("/api/ai/status")
def api_ai_status():
    return jsonify(pool.engine_info())


@app.get("/api/stream")
def api_stream():
    speed = max(0.25, min(48.0, float(request.args.get("speed", 1))))
    return Response(stream_with_context(stream(pool, _day(), speed)), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/number-recycling/check")
def api_recycling():
    """CAMARA Number Recycling style check (mock): {phoneNumber, specifiedDate} -> {phoneNumberRecycled}."""
    b = request.get_json(silent=True) or {}
    if not b.get("phoneNumber") or not b.get("specifiedDate"):
        return jsonify({"status": 400, "code": "INVALID_ARGUMENT", "message": "phoneNumber and specifiedDate are required"}), 400
    return jsonify(pool.recycling_check(str(b["phoneNumber"]), str(b["specifiedDate"])))


if __name__ == "__main__":
    # 5050, not 5000: macOS AirPlay Receiver already listens on port 5000
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5050)), debug=False, threaded=True)
