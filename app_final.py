import os
import time
import threading
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from flask import Flask, jsonify, render_template, request
from waitress import serve

app = Flask(__name__)

# --- CONFIGURACIÓN ---
RACE_WINDOW_MS = int(os.environ.get("RACE_WINDOW_MS", "200"))
PROTECTED_MODE = os.environ.get("PROTECTED_MODE", "false").lower() == "true"

# Cerraduras (Locks) para el modo protegido
_lock_coupon = threading.Lock()
_lock_cart = threading.Lock()

# --- ESTADOS GLOBALES ---
products = [
    {"id": 1, "name": "Chaqueta Premium", "price": 1000.0},
    {"id": 2, "name": "Zapatillas Pro", "price": 150.0}
]
coupon_used = False
cart = []
saldo_tienda = 500.0

# --- LOGS DE TRÁFICO (Para el monitor web) ---
traffic_logs = []

@app.before_request
def start_timer():
    request.start_time = time.time()

@app.after_request
def log_traffic(response):
    # No loguear las peticiones del propio monitor para no hacer ruido
    if request.path.startswith('/api/traffic') or request.path.startswith('/static') or request.path.startswith('/favicon'):
        return response
    
    duration = (time.time() - request.start_time) * 1000
    ua = request.headers.get('User-Agent', '')
    
    # Detectar si viene de Burp Suite o del navegador normal
    source = "Burp Suite" if "Burp" in ua else "Web"
    
    # Capturar un pedazo de la respuesta para mostrarla en la tabla
    try:
        resp_text = response.get_data(as_text=True)
        preview = resp_text[:100] + ("..." if len(resp_text) > 100 else "")
    except:
        preview = "-"

    log_entry = {
        "timestamp": datetime.utcnow().strftime('%H:%M:%S'),
        "source": source,
        "method": request.method,
        "path": request.path,
        "status": response.status_code,
        "duration_ms": round(duration, 1),
        "client_ip": request.remote_addr or "127.0.0.1",
        "response_preview": preview
    }
    
    traffic_logs.insert(0, log_entry) # El más nuevo primero
    if len(traffic_logs) > 100:
        traffic_logs.pop()
        
    return response

@app.route('/api/traffic')
def get_traffic():
    return jsonify({"count": len(traffic_logs), "logs": traffic_logs})

@app.route('/api/traffic/clear', methods=['POST'])
def clear_traffic():
    traffic_logs.clear()
    return jsonify({"status": "cleared"}), 200

# --- INTERFAZ GRÁFICA ---
@app.route("/")
def index(): return render_template("index.html")

@app.route("/guide")
def guide(): return render_template("guide.html")

# --- APIS DE LA TIENDA ---
@app.route("/api/products")
def get_products(): return jsonify(products)

@app.route("/api/cart/add", methods=["POST"])
def api_add_cart():
    global cart
    data = request.json
    product = next((p for p in products if p["id"] == data.get("product_id")), None)
    if product:
        cart.append(product)
        return jsonify({"status": "added", "cart": cart}), 200
    return jsonify({"status": "error"}), 404

@app.route("/api/checkout", methods=["POST"])
def api_checkout():
    global saldo_tienda, cart
    total = sum(i["price"] for i in cart)
    
    if PROTECTED_MODE:
        with _lock_cart:
            # Validación inicial
            if total > saldo_tienda:
                return jsonify({"status": "FAILED", "reason": "insufficient funds"}), 400
            
            time.sleep(RACE_WINDOW_MS / 1000.0)
            
            # Recalcular el total DESPUÉS del sleep (Mitigación)
            total_final = sum(i["price"] for i in cart)
            if total_final > saldo_tienda:
                return jsonify({"status": "FAILED", "reason": "cart changed"}), 400
                
            saldo_tienda -= total_final
            cart = []
            return jsonify({"status": "SUCCESS", "new_balance": saldo_tienda}), 200

    # Modo Vulnerable
    if total > saldo_tienda:
        return jsonify({"status": "FAILED", "reason": "insufficient funds"}), 400
    time.sleep(RACE_WINDOW_MS / 1000.0)
    saldo_tienda -= total
    cart = []
    return jsonify({"status": "SUCCESS", "new_balance": saldo_tienda}), 200

# --- RUTAS DE ATAQUE ---
@app.route("/attack/coupon")
def attack_coupon():
    global coupon_used
    if PROTECTED_MODE:
        with _lock_coupon:
            if coupon_used: return jsonify({"status": "FAILED", "reason": "already used"}), 400
            coupon_used = True
        return jsonify({"status": "SUCCESS"}), 200
    
    # Vulnerable
    if coupon_used: return jsonify({"status": "FAILED", "reason": "already used"}), 400
    time.sleep(RACE_WINDOW_MS / 1000.0)
    coupon_used = True
    return jsonify({"status": "SUCCESS"}), 200

@app.route("/attack/multi_endpoint")
def attack_multi():
    global saldo_tienda, cart
    if PROTECTED_MODE:
        with _lock_cart:
            total = sum(i["price"] for i in cart)
            if total > saldo_tienda: return jsonify({"status": "FAILED", "reason": "insufficient funds"}), 400
            time.sleep(RACE_WINDOW_MS / 1000.0)
            total_final = sum(i["price"] for i in cart)
            if total_final > saldo_tienda: return jsonify({"status": "FAILED", "reason": "cart changed"}), 400
            saldo_tienda -= total_final
            cart = []
            return jsonify({"status": "SUCCESS", "new_balance": saldo_tienda}), 200
    
    # Vulnerable
    total = sum(i["price"] for i in cart)
    if total > saldo_tienda: return jsonify({"status": "FAILED", "reason": "insufficient funds"}), 400
    time.sleep(RACE_WINDOW_MS / 1000.0)
    saldo_tienda -= total
    cart = []
    return jsonify({"status": "SUCCESS", "new_balance": saldo_tienda}), 200

# --- ESTADO Y RESET ---
@app.route("/api/status")
def status():
    return jsonify({
        "coupon_used": coupon_used, 
        "cart": cart,
        "saldo_tienda": saldo_tienda,
        "race_window_ms": RACE_WINDOW_MS,
        "protected_mode": PROTECTED_MODE
    })

@app.route("/api/reset", methods=["GET", "POST"]) # <-- CORREGIDO PARA ACEPTAR POST
def reset():
    global coupon_used, cart, saldo_tienda
    coupon_used = False
    cart = []
    saldo_tienda = 500.0
    traffic_logs.clear() # Limpiamos logs al reiniciar
    return jsonify({"status": "RESET"}), 200

if __name__ == "__main__":
    # Render asigna el puerto dinámicamente. Usamos 5000 por defecto si estamos en local.
    port = int(os.environ.get("PORT", 5000))
    print(f"Iniciando servidor Waitress en el puerto {port}...")
    serve(app, host="0.0.0.0", port=port, threads=50)
