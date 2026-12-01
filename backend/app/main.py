from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse

from app.config import settings
from app.database import engine, asegurar_columnas, asegurar_tablas_nuevas
from app.routers import departamentos, clases_familia, empleados, productos, movimientos, auth, usuarios, dashboard, baja_herramienta, incidencia_herramienta
from app.services.thumbnails import ruta_miniatura
from app.services.folio import asegurar_secuencia

# Alias con el que esta app se cuelga de IIS: http://gacenssv03/almacen/
# Debe coincidir con el `base` de frontend/vite.config.js y con el Alias
# configurado en IIS Manager.
ALIAS = "almacen"

# --- API tal cual ya existía, sin tocar routers ni prefijos ---
api = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
)

api.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Listados como /movimientos/ pesan varios MB en JSON crudo (texto muy
# repetitivo: nombres, status, rutas de foto) — comprime ~90%, y es la parte
# que más se siente en Wi-Fi de tableta/oficina, más que el tiempo del server.
api.add_middleware(GZipMiddleware, minimum_size=1000)

Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
asegurar_secuencia(engine)
# Primero crear las tablas nuevas (bajas_herramienta y afines) y luego
# alterar columnas — asegurar_columnas() ya incluye un ALTER sobre una de
# esas tablas nuevas, que fallaría si todavía no existe (DB recién creada).
asegurar_tablas_nuevas()
asegurar_columnas()
# El prefijo de URL siempre es "/uploads" (el frontend lo asume fijo en
# imageURL()), sin importar el valor de UPLOAD_DIR — que en el servidor es
# una ruta absoluta de disco (D:\...\uploads), no algo usable como URL.
api.mount(
    "/uploads",
    StaticFiles(directory=settings.UPLOAD_DIR),
    name="uploads",
)


@api.get("/thumb/{ruta:path}", tags=["Salud"])
def miniatura(ruta: str):
    """Versión chica (240px) de una foto/firma, generada y cacheada la primera
    vez que se pide — para listas con muchas filas (Control de Resguardo,
    Productos, etc.) donde la original de 100+ KB por foto hacía lento el
    scroll conforme se descargaban las que van entrando en pantalla.

    Cuando se reemplaza una foto (misma fila, misma columna), la ruta queda
    IDÉNTICA a la de antes (ver guardar_bytes) — con "max-age" los navegadores
    que ya habían cargado esa URL se quedaban con la foto vieja en caché hasta
    7 días, aunque el servidor ya tuviera la nueva (esto causó que una foto
    tomada en la tablet no coincidiera con la que se veía en la laptop).
    "no-cache" no significa "no cachear": el navegador sigue guardando el
    archivo, pero cada vez revalida con el servidor (If-Modified-Since/ETag,
    que FileResponse ya pone solo) en vez de usar la copia vieja a ciegas."""
    destino = ruta_miniatura(ruta)
    if destino is None:
        original = Path(settings.UPLOAD_DIR) / ruta
        if not original.is_file():
            raise HTTPException(404, "Archivo no encontrado")
        return FileResponse(original, headers={"Cache-Control": "no-cache"})
    return FileResponse(destino, headers={"Cache-Control": "no-cache"})


@api.get("/", tags=["Salud"])
def root():
    return {"app": settings.APP_NAME, "version": settings.APP_VERSION, "status": "ok"}


api.include_router(auth.router)
api.include_router(usuarios.router)
api.include_router(departamentos.router)
api.include_router(clases_familia.router)
api.include_router(empleados.router)
api.include_router(productos.router)
api.include_router(movimientos.router)
api.include_router(dashboard.router)
api.include_router(baja_herramienta.router)
api.include_router(incidencia_herramienta.router)


# --- app envolvente: la que corre IIS en el servidor (ver runserver.py) ---
# En desarrollo local se sigue usando `api` directo (uvicorn app.main:api),
# así las rutas del día a día no cambian (http://localhost:8001/productos).
# Solo el servidor usa `app`, que cuelga la misma API bajo /almacen/api y
# además sirve el build del frontend (frontend/dist -> backend/dist).
app = FastAPI()
app.mount(f"/{ALIAS}/api", api)  # debe registrarse antes del catch-all de abajo

DIST = Path(__file__).resolve().parent.parent / "dist"

# Carpeta para el APK + version.json del autoactualizador del APK (ver
# utils/actualizador.js en el frontend) — aparte de `dist` a propósito: ese
# se borra entero en cada `npm run build` (emptyOutDir), y se perdería el
# APK/version.json ya publicados. No viaja con git (igual que uploads/),
# se copia a mano al servidor (ver README).
DESCARGAS = Path(__file__).resolve().parent.parent / "descargas"
DESCARGAS.mkdir(parents=True, exist_ok=True)
# El APK lee version.json desde su WebView (origen http://localhost): sin
# encabezados CORS el navegador bloquea la respuesta y el aviso de
# actualización nunca sale. Solo aquí y no en toda `app`: /api ya trae su
# propio CORSMiddleware y duplicar el encabezado también lo rompe.
app.mount(
    f"/{ALIAS}/descargas",
    CORSMiddleware(StaticFiles(directory=DESCARGAS), allow_origins=settings.cors_origins_list, allow_methods=["GET"]),
    name="descargas",
)

if DIST.exists():
    app.mount(f"/{ALIAS}/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get(f"/{ALIAS}")
    async def redirect_root():
        return RedirectResponse(f"/{ALIAS}/")

    @app.get(f"/{ALIAS}/{{full_path:path}}")
    async def serve_spa(full_path: str):
        file_path = DIST / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(DIST / "index.html")
