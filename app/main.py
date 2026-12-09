"""Backend FastAPI de KPIBot Inventario - Adaptado para Groq."""
import os
import sys
from pathlib import Path
import json

import stripe
from groq import Groq
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from acceso import (
    ErrorAcceso, SUPABASE_ANON_KEY, SUPABASE_URL, actualizar_por_suscripcion_stripe,
    actualizar_suscripcion, obtener_usuario,
)

load_dotenv()

MCP_URL = os.getenv("MCP_URL", "http://127.0.0.1:8001/mcp")
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
STRIPE_PRICE_ID = os.getenv("STRIPE_PRICE_ID", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
stripe.api_key = os.getenv("STRIPE_SECRET_KEY", "")

# Configuración de Groq
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
cliente_groq = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

SISTEMA = (
    "Eres KPIBot, un asistente experto en inventario. "
    "REGLA ESTRICTA: Si el usuario pregunta sobre productos, ventas, stock o reportes, "
    "ESTÁS OBLIGADO a usar una de las herramientas disponibles. NUNCA respondas con texto "
    "si puedes usar una herramienta. No inventes datos. "
    "Responde en español, claro y breve."
)

# ---------- configuración de la app ----------
app = FastAPI(title="KPIBot Inventario")
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# ---------- autenticación ----------
def usuario_actual(authorization: str = Header(default="")) -> dict:
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    try:
        usuario = obtener_usuario(token)
    except ErrorAcceso as e:
        raise HTTPException(status_code=401 if e.code == "NO_SESSION" else 403, detail=e.mensaje)
    usuario["_token"] = token
    return usuario

@app.get("/")
def inicio():
    return FileResponse(STATIC / "index.html")

@app.get("/api/config")
def config():
    return {"supabase_url": SUPABASE_URL, "supabase_anon_key": SUPABASE_ANON_KEY}

@app.get("/api/me")
def me(u: dict = Depends(usuario_actual)):
    return {k: u[k] for k in ("nombre", "rol", "tienda_id", "plan", "estado", "vigente_hasta")}

# ---------- chatbot (cliente MCP + Groq) ----------
class Mensaje(BaseModel):
    mensaje: str = Field(min_length=1, max_length=1000)

def convertir_herramientas_mcp_a_groq(tools_mcp):
    """Convierte las herramientas del MCP al formato de OpenAI/Groq."""
    declaraciones = []
    for t in tools_mcp:
        schema = t.inputSchema.copy()
        
        # LIMPIEZA CRÍTICA: Quitamos 'anyOf' que Groq no soporta bien
        if "properties" in schema:
            for key, prop in schema["properties"].items():
                if "anyOf" in prop:
                    for opcion in prop["anyOf"]:
                        if opcion.get("type") != "null":
                            schema["properties"][key] = opcion
                            break
                            
        declaraciones.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": schema
            }
        })
    return declaraciones

@app.post("/api/chat")
async def chat(entrada: Mensaje, u: dict = Depends(usuario_actual)):
    if not GROQ_API_KEY:
        raise HTTPException(status_code=500, detail="Falta configurar GROQ_API_KEY en el .env")
    
    llamadas = []
    try:
        headers = {
            "Authorization": f"Bearer {u['_token']}",
            "Accept": "application/json, text/event-stream"
        }
        async with streamablehttp_client(MCP_URL, headers=headers, timeout=60) as (leer, escribir, _):
            async with ClientSession(leer, escribir) as sesion:
                await sesion.initialize()
                tools_mcp = (await sesion.list_tools()).tools
                groq_tools = convertir_herramientas_mcp_a_groq(tools_mcp)
                
                mensajes = [
                    {"role": "system", "content": SISTEMA},
                    {"role": "user", "content": entrada.mensaje}
                ]
                
                # Bucle para manejar herramientas
                for _ in range(5):
                    respuesta = cliente_groq.chat.completions.create(
                        model="qwen/qwen3.8-27b", # El modelo que te funciona
                        messages=mensajes,
                        tools=groq_tools,
                        tool_choice="auto",
                        max_tokens=1000
                    )
                    
                    mensaje_respuesta = respuesta.choices[0].message
                    
                    # SI NO PIDIÓ HERRAMIENTA, RESPONDEMOS Y CORTAMOS EL BUCLE
                    if not mensaje_respuesta.tool_calls:
                        return {"respuesta": mensaje_respuesta.content, "herramientas_usadas": llamadas}
                    
                    # Si pidió herramientas, las ejecutamos
                    mensajes.append(mensaje_respuesta)
                    
                    for tool_call in mensaje_respuesta.tool_calls:
                        nombre = tool_call.function.name
                        args = json.loads(tool_call.function.arguments)
                        
                        res = await sesion.call_tool(nombre, args)
                        salida = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                        
                        llamadas.append({"herramienta": nombre, "entrada": args, "error": bool(res.isError)})
                        
                        mensajes.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "name": nombre,
                            "content": salida
                        })
                
                return {"respuesta": "No pude completar la consulta.", "herramientas_usadas": llamadas}
                
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=502, detail=f"Error interno: {str(e)}")

# ---------- pagos (Stripe) ----------
@app.post("/api/checkout")
def checkout(u: dict = Depends(usuario_actual)):
    if not stripe.api_key or not STRIPE_PRICE_ID:
        raise HTTPException(status_code=500, detail="Falta configurar Stripe.")
    if u["plan"] == "premium":
        raise HTTPException(status_code=400, detail="La cuenta ya es premium.")
    sesion = stripe.checkout.Session.create(
        mode="subscription",
        line_items=[{"price": STRIPE_PRICE_ID, "quantity": 1}],
        success_url=f"{BASE_URL}/?pago=ok",
        cancel_url=f"{BASE_URL}/?pago=cancelado",
        client_reference_id=u["id"],
    )
    return {"url": sesion.url}

@app.post("/stripe/webhook")
async def webhook(request: Request):
    cuerpo = await request.body()
    firma = request.headers.get("stripe-signature", "")
    try:
        evento = stripe.Webhook.construct_event(cuerpo, firma, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(status_code=400, detail="Firma inválida")
    tipo, obj = evento["type"], evento["data"]["object"]
    if tipo == "checkout.session.completed":
        actualizar_suscripcion(obj["client_reference_id"], "premium", "active", obj.get("customer"), obj.get("subscription"))
    elif tipo == "customer.subscription.deleted":
        actualizar_por_suscripcion_stripe(obj["id"], "free", "canceled")
    elif tipo == "invoice.payment_failed" and obj.get("subscription"):
        actualizar_por_suscripcion_stripe(obj["subscription"], "free", "past_due")
    return {"recibido": True}
