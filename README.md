# KPIBot Inventario

Proyecto integrador de Programación Lógica y Funcional (Unidad 4, ITNL). Aplicación web donde un **chatbot con IA** responde sobre el inventario y las ventas de una tienda. El chatbot usa **MCP** para consultar datos reales de dos bases de datos, con autenticación, roles y un plan premium cobrado en modo sandbox (de pruebas).

> Estado: **Avance 2** (aplicación parcialmente funcional). Lo que falta para el Avance 3 está en la sección de limitaciones.

## Integrantes

- Oscar Felipe Santiago Gallegos
- Eliab Alvarado Nava
- [nombres de los demás integrantes]

Equipo: [NN] · Grupo: [grupo]

## Arquitectura

![Arquitectura](docs/arquitectura.png)

| Pieza | Tecnología | Función |
|---|---|---|
| Interfaz | HTML + JavaScript (Supabase JS) | Login y chat |
| Backend | FastAPI (Python) | Valida la sesión, es cliente MCP y se comunica con la IA y con el proveedor de pagos |
| Servidor MCP | FastMCP (Python), Streamable HTTP | Expone las herramientas de solo lectura |
| IA del chatbot | API de GroqCloud | Interpreta la pregunta y elige qué herramienta MCP usar |
| Base 1 | Supabase Postgres | Usuarios, roles y suscripciones |
| Base 2 | SQLite (`inventario.db`) | Productos y ventas ficticios |
| Pagos | Stripe Checkout (sandbox) | Plan premium |

Flujo: el usuario inicia sesión → escribe en el chat → el backend valida la sesión y, como cliente MCP, descubre las herramientas del servidor MCP → se las ofrece a la IA de GroqCloud → la IA elige una herramienta → el servidor MCP valida usuario, rol y tienda, consulta la base y responde → la IA redacta la respuesta con datos reales.

## Las dos bases de datos

**Base 1: Supabase Postgres** (`supabase_schema.sql`). Se accede desde `acceso.py` con la API REST de Supabase y la service role key, solo desde el servidor. Tiene RLS activado y sin políticas públicas.

| Tabla | Campos |
|---|---|
| `profiles` | id (= usuario de Auth), nombre, rol (`usuario` o `admin`), tienda_id, creado_en |
| `subscriptions` | id, user_id (único, referencia a profiles), plan (`free`/`premium`), estado, stripe_customer_id, stripe_subscription_id, vigente_hasta |

Un disparador crea el perfil (rol `usuario`, tienda 1 a 3) y la suscripción gratuita cuando alguien se registra.

**Base 2: SQLite** (`crear_bd.py`). Se crea con datos ficticios reproducibles (42 productos y 1315 ventas en 3 tiendas) y se abre en modo solo lectura desde el servidor MCP con consultas parametrizadas.

| Tabla | Campos |
|---|---|
| `productos` | id, tienda_id, nombre, categoria, precio, stock, stock_minimo |
| `ventas` | id, tienda_id, producto_id (→ productos), fecha, cantidad, total |

Relación entre bases: `profiles.tienda_id` (Base 1) decide qué filas de `productos` y `ventas` (Base 2) puede consultar cada usuario.

## Instalación

Requiere Python 3.10 o superior.

```bash
git clone https://github.com/EliabAlvaa/proyecto_mcp.git
cd proyecto_mcp
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # Windows: copy .env.example .env
python crear_bd.py
```

## Variables de entorno

Se definen en `.env` (nunca se sube a GitHub). Los nombres están en `.env.example`; no se publican valores secretos:

`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `INVENTARIO_DB`, `MCP_HOST`, `MCP_PORT`, `MCP_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID`, `STRIPE_WEBHOOK_SECRET`, `BASE_URL`, `MODO_DEMO`.

## Configuración paso a paso

1. **Supabase:** crea un proyecto, abre *SQL Editor* y ejecuta `supabase_schema.sql`. En *Project Settings > API* copia la URL, la `anon key` y la `service_role key` al `.env`.
2. **GroqCloud:** crea una API key en la consola de GroqCloud y ponla en `GROQ_API_KEY`; indica en `GROQ_MODEL` el modelo con soporte de herramientas que usa el chatbot.
3. **Pagos (sandbox):** activa el modo de pruebas del proveedor, crea un producto con precio recurrente y copia la llave secreta de prueba y el id del precio al `.env`.
4. **Webhook local:** con la herramienta de línea de comandos del proveedor, reenvía los eventos a `localhost:8000/stripe/webhook` y copia el secreto del webhook a `STRIPE_WEBHOOK_SECRET`.

## Ejecución

En dos terminales (con el entorno virtual activado):

```bash
python servidor_mcp.py                       # servidor MCP en http://127.0.0.1:8001/mcp
uvicorn app.main:app --port 8000             # aplicación en http://127.0.0.1:8000
```

Abre http://127.0.0.1:8000, crea una cuenta, inicia sesión y pregunta, por ejemplo: "¿Qué productos están bajo de stock?".

Para probar un administrador: registra un usuario y ejecuta en Supabase el `update` comentado al final de `supabase_schema.sql`.

## Herramientas MCP (Avance 2: 3 de 6)

Todas son de solo lectura. El usuario y su tienda salen del token de sesión (cabecera `Authorization`), nunca de lo que escriba el chatbot.

| Herramienta | Propósito | Entrada | Salida | Base | Plan |
|---|---|---|---|---|---|
| `get_my_plan` | Plan, estado y rol de la cuenta | ninguna | nombre, rol, plan, estado, vigente_hasta | 1 | Gratis |
| `listar_productos` | Productos de la tienda | `categoria` (opcional, 1 a 40 caracteres) | total y lista de productos | 2 | Gratis |
| `productos_bajo_stock` | Productos con stock menor al mínimo | ninguna | total y lista con faltante | 2 | Gratis |

Errores (se devuelven como error de herramienta MCP): `NO_SESSION` (sin token o token inválido), `FORBIDDEN` (cuenta sin perfil o sin tienda), `INVALID_INPUT` (entrada inválida) e `INTERNAL` (falla del servidor, sin detalles internos).

## Roles y permisos

- **usuario:** ve únicamente los datos de su tienda.
- **admin:** ve las tres tiendas.
- La autorización se hace en el servidor (`acceso.py` y el servidor MCP), no solo en la interfaz.

## Pagos (sandbox)

1. El usuario toca "Hacerme premium" y el backend crea una sesión de Checkout.
2. Paga con una tarjeta de prueba del proveedor (`4242 4242 4242 4242` en Stripe, con cualquier fecha futura y CVC). Nunca se usan tarjetas reales.
3. El proveedor envía el webhook `checkout.session.completed` a `/stripe/webhook`; el backend verifica la firma y marca la suscripción como premium.
4. `customer.subscription.deleted` e `invoice.payment_failed` regresan la cuenta al plan gratuito.

Para operación real: crear la cuenta del proveedor en modo producción, cambiar `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID` y `STRIPE_WEBHOOK_SECRET` por los reales y registrar la URL pública del webhook con los tres eventos anteriores.

## Pruebas

Prueba del servidor MCP con un cliente MCP real (modo demo, sin cuentas externas):

```bash
# Terminal 1 (Linux/Mac)                      # PowerShell: $env:MODO_DEMO="1"; python servidor_mcp.py
MODO_DEMO=1 python servidor_mcp.py
# Terminal 2
python probar_mcp.py
```

Resultado esperado: `11/11 pruebas correctas` (descubrimiento de herramientas, datos contra SQLite, aislamiento por tienda, plan gratis y premium, vista de admin y errores). `MODO_DEMO` **debe estar en 0** en cualquier entorno real.

## Evidencia del Avance 2

Las capturas están en `docs/evidencia/`:

| Requisito | Evidencia |
|---|---|
| Autenticación | `01_autenticacion.png` |
| Base 1 (Supabase) | `02_supabase_tablas.png` |
| Base 2 (SQLite) | `03_sqlite_consulta.png` |
| Herramientas MCP con cliente real | `04_probar_mcp.png` |
| Primer flujo del chatbot | `05_chatbot_herramienta.png` |
| Pago en sandbox | `06_pago_checkout.png`, `07_pago_webhook_plan_premium.png` |

## Cómo revisar este avance

1. Clona el repositorio y sigue las secciones de instalación y configuración.
2. Para una revisión rápida sin cuentas externas, ejecuta la sección de pruebas (modo demo).
3. Para la revisión completa, inicia el servidor MCP y la aplicación, crea una cuenta, pregunta en el chat y prueba el pago con la tarjeta de prueba.
4. El documento del avance está en `docs/` y se envió al correo del docente.

## Seguridad básica

Llaves solo en variables de entorno, `.env` ignorado por Git, validación de entradas, consultas parametrizadas, SQLite en modo solo lectura, verificación de firma en el webhook y RLS activado en Supabase sin políticas públicas.

## Limitaciones actuales (se completan en el Avance 3)

- Faltan 3 herramientas MCP: `buscar_producto`, `comparar_periodos` y `reporte_inventario` (estas dos últimas son premium).
- Falta el despliegue en staging o producción con HTTPS.
- Faltan pruebas automáticas de la API y de los webhooks.

## Enlaces

- Repositorio: https://github.com/EliabAlvaa/proyecto_mcp
- Propuesta (Avance 1) y documento del Avance 2: carpeta `docs/`
- Despliegue: pendiente (Avance 3)