"""Réentraînement du modèle d'éligibilité express, quand il y a assez de nouvelles données.

L'entraînement est un processus d'exécution, pas de construction : il n'a rien à faire
dans la CI/CD. On réentraîne dès qu'il y a suffisamment de nouvelles commandes.

    check_new_orders ──► train ──► remember_order_count ──► reload_api

- check_new_orders : compte les commandes dans MongoDB et compare au nombre connu lors
  du dernier entraînement (Variable Airflow). En dessous de MIN_NEW_ORDERS, le run
  s'arrête là (tâches suivantes « skipped »).
- train : relance le conteneur `train` défini par docker-compose.prod.yml. Airflow ne
  redéfinit pas le job : image, volumes, secrets et durcissement (rootless, lecture
  seule, cap_drop) restent ceux de Compose.
- remember_order_count : mémorise le nombre de commandes ayant servi à l'entraînement.
- reload_api : redémarre l'API, qui ne charge le modèle qu'au démarrage, et attend
  qu'elle soit de nouveau saine.

Airflow parle à Docker via un proxy (docker-socket-proxy) qui n'autorise que les
opérations sur les conteneurs, jamais le socket Docker brut.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone

import docker
from airflow.decorators import dag, task
from airflow.exceptions import AirflowException
from airflow.models import Variable
from pymongo import MongoClient

logger = logging.getLogger(__name__)

COMPOSE_PROJECT = os.environ.get("COMPOSE_PROJECT", "livraison-express-prod")
MIN_NEW_ORDERS = int(os.environ.get("MIN_NEW_ORDERS", "500"))
SCHEDULE = os.environ.get("RETRAIN_SCHEDULE", "@hourly")
COUNT_VARIABLE = "orders_at_last_training"


def _compose_container(service: str):
    """Conteneur d'un service Compose, retrouvé par ses labels (pas par son nom)."""
    client = docker.from_env()  # DOCKER_HOST=tcp://docker-proxy:2375
    containers = client.containers.list(
        all=True,
        filters={
            "label": [
                f"com.docker.compose.project={COMPOSE_PROJECT}",
                f"com.docker.compose.service={service}",
            ]
        },
    )
    if not containers:
        raise AirflowException(
            f"Service `{service}` introuvable dans le projet {COMPOSE_PROJECT} : "
            "lancer d'abord docker-compose.prod.yml."
        )
    return containers[0]


@dag(
    dag_id="retrain_express_model",
    description="Réentraîne le modèle quand MongoDB contient assez de nouvelles commandes",
    schedule=SCHEDULE,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,  # jamais deux entraînements en parallèle sur le même volume
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["livraison-express", "ml"],
)
def retrain_express_model():
    @task.short_circuit
    def check_new_orders(ti=None) -> bool:
        with MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=5000) as client:
            count = client.get_default_database().orders.count_documents({})
        ti.xcom_push(key="order_count", value=count)

        last = Variable.get(COUNT_VARIABLE, default_var=None)
        if last is None:
            # Premier passage : le modèle vient d'être entraîné par `docker compose up`,
            # on prend le volume actuel comme référence.
            Variable.set(COUNT_VARIABLE, count)
            logger.info("Référence initiale : %d commandes, pas de réentraînement.", count)
            return False

        new_orders = count - int(last)
        logger.info(
            "%d commandes (%d nouvelles depuis le dernier entraînement, seuil %d).",
            count, new_orders, MIN_NEW_ORDERS,
        )
        return new_orders >= MIN_NEW_ORDERS

    @task(execution_timeout=timedelta(minutes=30))
    def train() -> None:
        container = _compose_container("train")
        started = datetime.now(timezone.utc)
        container.start()
        result = container.wait(timeout=1800)
        for line in container.logs(since=started).decode(errors="replace").splitlines():
            logger.info("[train] %s", line)
        if result["StatusCode"] != 0:
            raise AirflowException(f"Entraînement en échec (code {result['StatusCode']}).")

    @task
    def remember_order_count(ti=None) -> None:
        count = ti.xcom_pull(task_ids="check_new_orders", key="order_count")
        Variable.set(COUNT_VARIABLE, count)

    @task(execution_timeout=timedelta(minutes=5))
    def reload_api() -> None:
        container = _compose_container("api")
        container.restart(timeout=30)
        for _ in range(60):
            time.sleep(5)
            container.reload()
            status = container.attrs["State"].get("Health", {}).get("Status")
            if status == "healthy":
                logger.info("API redémarrée avec le nouveau modèle.")
                return
        raise AirflowException("L'API n'est pas redevenue saine après le redémarrage.")

    check_new_orders() >> train() >> remember_order_count() >> reload_api()


retrain_express_model()
