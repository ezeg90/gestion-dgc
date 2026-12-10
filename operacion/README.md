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
   Environment → `ADMIN_PASSWORD`. Se entrega junto con la URL.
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

## Casos especiales

- **DGC (piloto)**: su servicio `gestion-dgc-api` se creó desde el repo, no desde
  la imagen. `render_servicio` en `clientes/dgc.yaml` lo indica y el deploy
  manda el commit en lugar de la imagen. Para que solo se despliegue cuando lo
  pedís, apagar en Render *Settings → Auto-Deploy* de ese servicio.
- **Baja**: borrar el environment `cliente-<id>`. El cliente decide si conserva
  o borra su cuenta de Render; los datos siempre quedan de su lado.
