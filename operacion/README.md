# Operación de clientes (runbook)

Todo se hace desde **GitHub → Actions**. Cada cliente corre la misma imagen
(`ghcr.io/ezeg90/gestion-dgc`) en **su propia cuenta de Render**, con su base y
su `clientes/<id>.yaml`. La API key de Render de cada cliente vive solo en el
environment de GitHub `cliente-<id>`.

## Preparación única (una vez)

1. **Imagen pública**: GitHub → tu perfil → Packages → `gestion-dgc` →
   Package settings → Change visibility → Public. Así Render la descarga sin token.
2. **Proteger `main`**: Settings → Branches → Add rule `main` → *Require a pull
   request before merging* (0 aprobaciones) + *Require status checks to pass*
   → `test`. Sin CI verde no se mergea.

## Alta de un cliente

1. **Ficha**: el cliente completa el formulario de alta (`alta-<id>.json`).
2. **Config**: se crea `clientes/<id>.yaml` desde `_plantilla.yaml` por pull
   request. El CI valida que cargue.
3. **Cuenta Render del cliente**: crea su cuenta y una API key
   (Account Settings → API Keys). Ver el PAP de alta en Render.
4. **Environment**: GitHub → Settings → Environments → New environment
   `cliente-<id>` → Add secret `RENDER_API_KEY` = la key del cliente.
   Opcional: *Required reviewers* = vos, para aprobar cada deploy con un clic.
5. **Alta**: Actions → *Alta de cliente* → Run workflow (id, plan `free`,
   región `virginia`, email del admin, dominio opcional). Crea `sgi-<id>-db`
   y `sgi-<id>` y hace el primer deploy. Se puede repetir sin duplicar nada.
6. **Contraseña del admin**: la genera Render; está en el servicio →
   Environment → `ADMIN_PASSWORD`. Se entrega junto con la URL. Es temporal: al
   entrar por primera vez el sistema pide elegir otra.
7. **URL**: se carga `url:` en `clientes/<id>.yaml` para que aparezca en el tablero.
8. **Dominio** (opcional): el cliente agrega un CNAME de su dominio apuntando a
   `sgi-<id>.onrender.com`.

Panel del cliente: `https://sgi-<id>.onrender.com/panel/` (o su dominio).

## Nueva versión

1. Merge a `main` publica la imagen `sha-xxxxxxx`. Para una versión con nombre,
   crear el tag `v1.2.3` (Releases → Draft a new release) y el CI publica `v1.2.3`.
2. Actions → *Deploy a clientes* → versión (`v1.2.3`, un commit o vacío = último
   de main) y clientes (`demo`, `dgc,otro` o `todos`). Primero `demo`, después el resto.
3. Si un deploy falla, la versión anterior sigue andando (Render no corta el
   tráfico hasta que la nueva pasa `/health`).

## Rollback

Actions → *Deploy a clientes* con la versión anterior (tag o commit) y el
cliente afectado. Las migraciones de base no se deshacen solas: si la versión
nueva cambió el esquema, revisar antes de volver atrás.

## Estado y soporte

Actions → *Estado de clientes* → última corrida: semáforo por cliente
(🟢 al día, 🟡 versión anterior, 🔴 no responde, ⚪ sin URL), con versión y link
al panel. Corre todos los días a las 8:00 y cuando lo pidas.

## Usuarios y accesos

El administrador del cliente maneja a su gente desde el panel → *Usuarios*:
alta (el sistema genera una contraseña temporal que se muestra una sola vez),
cambio de rol, baja y *Nueva contraseña* si alguien la olvidó.

| Rol | Puede |
|---|---|
| Administrador | Todo, incluidos usuarios, configuración, auditoría, importación y copias |
| Administración | Toda la operación y las finanzas |
| Ventas | Clientes, presupuestos, pedidos, remitos y cobros. Ve productos y precios, sin costos |
| Solo consulta | Ve la operación y las finanzas, no modifica nada (contador) |

La tabla vive en `backend/app/core/permisos.py`. Un módulo nuevo se registra en
`app/main.py` con su permiso; si un rol no lo tiene en la tabla, no entra.

- **5 contraseñas mal** bloquean ese email 15 minutos. *Nueva contraseña* lo desbloquea.
- **Cambiar rol, contraseña o desactivar** cierra las sesiones abiertas de esa persona.
- **El único administrador perdió su contraseña**: en la Shell del servicio en
  Render (planes pagos), `python -m app.restablecer_clave email@del.admin`.

- **Límite de peticiones** por IP y por minuto: 600 en la API, 30 en el ingreso y
  60 en los links compartidos (`backend/app/core/limites.py`).
- **Avisos**: el administrador ve en *Auditoría* la actividad para mirar de los
  últimos 7 días, y al entrar se le avisa si hubo un ingreso bloqueado en el día.
- **Dependencias**: la acción *Dependencias seguras* corre los lunes y falla (con
  mail de GitHub) si aparece una vulnerabilidad conocida.
- **Base cerrada a internet**: las altas nuevas nacen sin acceso externo. En las
  anteriores, revisar base → *Access Control*. Para restaurar desde tu
  computadora hay que agregar tu IP ahí y sacarla al terminar.

## Copias de seguridad

Hay dos capas y conviene usar las dos:

1. **Render** guarda solo la historia de los últimos 3 días en bases pagas (7 con
   el plan Pro del workspace) y permite volver a un momento exacto: base →
   *Recovery*. **Las bases gratuitas no tienen ninguna copia.**
   ([documentación](https://render.com/docs/postgresql-backups))
2. **Copia propia**: panel → *Copia de seguridad* (solo administrador). Baja un zip
   con toda la base. Una por semana, guardada fuera de Render y nunca en este
   repositorio, que es público.

**Restaurar una copia propia** (siempre en una base nueva; el comando se niega a
escribir sobre una que ya tenga tablas):

1. Crear una base Postgres vacía en Render y copiar su *External Database URL*.
2. Desde `backend/`, con las dependencias instaladas:
   `DATABASE_URL=<url nueva> SECRET_KEY=x python -m app.restaurar copia-<id>-<fecha>.zip`
3. En el servicio, cambiar `DATABASE_URL` por la *Internal Database URL* de la base
   nueva y revisar el panel antes de borrar la base vieja.

## Casos especiales

- **DGC (piloto)**: su servicio `gestion-dgc-api` se creó desde el repo, no desde
  la imagen. `render_servicio` en `clientes/dgc.yaml` lo indica y el deploy
  manda el commit en lugar de la imagen. Para que solo se despliegue cuando lo
  pedís, apagar en Render *Settings → Auto-Deploy* de ese servicio.
- **Baja**: borrar el environment `cliente-<id>`. El cliente decide si conserva
  o borra su cuenta de Render; los datos siempre quedan de su lado.
