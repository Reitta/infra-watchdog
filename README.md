# InfraWatchdog

![Dashboard de InfraWatchdog](docs/dashboard.png)

InfraWatchdog centraliza el monitoreo de equipos Windows y Linux. Recibe métricas de cada nodo, detecta degradaciones y caídas de servicios, registra incidentes y avisa por Telegram. El dashboard permite consultar el estado de la flota y el historial reciente de incidentes desde un solo lugar.

## Arquitectura

```mermaid
flowchart LR
    A["Agente Python · psutil"] -->|"Métricas JSON · X-API-Key"| B["FastAPI · motor de reglas y heartbeat"]
    B --> C["PostgreSQL o SQLite"]
    B --> D["Telegram · alertas y recuperaciones"]
    B -->|"API de consulta"| E["Dashboard web"]
```

**Stack** · Python, FastAPI, Uvicorn, SQLAlchemy, PostgreSQL, SQLite, psutil, HTML/CSS/JavaScript, pytest y Docker Compose.

- **Métricas y reglas** · Monitoreo de CPU, RAM, disco, latencia y servicios con umbrales configurables.
- **Cooldown anti-spam** · Mientras haya un incidente abierto dentro de la ventana de cooldown, las muestras críticas del mismo nodo y tipo no generan otro incidente ni otra alerta.
- **Auto-resolución** · Una muestra normal cierra los incidentes abiertos del tipo correspondiente y registra la hora de recuperación.
- **Auto-remediación de servicios** · El agente puede intentar iniciar servicios detenidos en Windows o reiniciarlos en Linux con systemd. Requiere permisos en el equipo monitoreado y se controla con `auto_heal` en [agent/config.yaml](agent/config.yaml).
- **Heartbeat** · El backend revisa los nodos cada 30 segundos, los marca como caídos al detectar más de 45 segundos sin métricas y los recupera cuando vuelve a recibir datos.
- **Autenticación** · El endpoint de ingesta exige `X-API-Key`. El dashboard y los endpoints de consulta son accesibles sin clave.

## Ejecución local

Desde la raíz del repositorio, con Python 3.12, crea el entorno virtual e instala las dependencias. Ejemplo para PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn backend.app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

En Linux, activa el entorno con `source venv/bin/activate` y copia la configuración con `cp .env.example .env`. El backend crea las tablas al arrancar y usa SQLite con los valores de ejemplo. Si las credenciales de Telegram quedan vacías, las alertas se muestran en los logs.

En otra terminal, activa el mismo entorno virtual y ejecuta el agente desde la raíz:

```powershell
$env:API_KEY = "dev-secret-key"
python -m agent.collector
```

Usa el mismo valor de `API_KEY` que configuraste en `.env`. En Linux, el equivalente es `export API_KEY=dev-secret-key`. El agente envía muestras cada 10 segundos con la configuración de ejemplo. Puedes cambiar los servicios que supervisa en [agent/config.yaml](agent/config.yaml) y usar `SERVER_URL` para indicar el endpoint completo de ingesta de otro servidor.

- [Dashboard](http://127.0.0.1:8000/)
- [API interactiva](http://127.0.0.1:8000/docs)

## Docker Compose

Copia `.env.example` a `.env` si aún no lo has hecho. Desde la raíz ejecuta:

```sh
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

Compose levanta PostgreSQL 16 con un volumen persistente y configura el backend para conectarse al servicio `db`. El dashboard queda disponible en [localhost:8000](http://127.0.0.1:8000/). Ejecuta el agente en el equipo que quieras monitorear con los pasos de ejecución local. Para detener los contenedores usa `docker compose down`.

## Pruebas

Con el entorno virtual activado, ejecuta desde la raíz:

```sh
python -m pytest
```

La suite del evaluador usa SQLite en memoria y comprueba la apertura de incidentes por CPU alta, la supresión de duplicados durante el cooldown, la resolución al volver a un valor normal y la detección de servicios caídos.
