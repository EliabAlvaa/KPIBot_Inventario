# Evidencia del Avance 2

Guarda las capturas en `docs/evidencia/` y enlázalas desde el correo o el README.

| # | Requisito del Avance 2 | Cómo demostrarlo | Evidencia |
|---|---|---|---|
| 1 | Autenticación | Crear cuenta, iniciar sesión y ver "rol / plan" en la pantalla | Captura de la app con la sesión iniciada |
| 2 | Dos bases conectadas | Supabase: tablas `profiles` y `subscriptions` con el usuario. SQLite: `python crear_bd.py` y una consulta desde el chat | Captura de Supabase y del chat con datos de productos |
| 3 | Tres herramientas MCP funcionando | Ejecutar `python probar_mcp.py` con el servidor en modo demo | Captura de la terminal con `11/11 pruebas correctas` |
| 4 | Primer flujo del chatbot | Preguntar "¿Qué productos están bajo de stock?" y mostrar la línea "Herramientas MCP: productos_bajo_stock" | Captura del chat |
| 5 | Pago en modo prueba | Pulsar "Hacerme premium", pagar con `4242 4242 4242 4242` y ver el plan en premium | Captura de Stripe Checkout, del evento en el dashboard de Stripe y del plan premium |
| 6 | README inicial | Archivo `README.md` en el repositorio | Enlace al README |
| 7 | Código y evidencia en GitHub | Hacer commit y push de todo, incluida `docs/evidencia/` | Enlace al repositorio |

## Comandos para reproducir

```bash
pip install -r requirements.txt
python crear_bd.py
MODO_DEMO=1 python servidor_mcp.py      # terminal 1
python probar_mcp.py                    # terminal 2
```

## Antes de enviar

- Verifica que `.env` NO esté en GitHub (`git status` no debe mostrarlo).
- Abre el repositorio en una ventana de incógnito y comprueba que se ve.
- Revisa que `MODO_DEMO=0` en el `.env` que uses con Supabase.
