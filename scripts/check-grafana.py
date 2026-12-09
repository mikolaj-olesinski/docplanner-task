"""Verify the provisioned dashboards after one integration test run on a fresh stack."""

import base64
import json
import os
import sys
import time
from collections import Counter
from urllib.request import Request, urlopen


class Grafana:
    def __init__(self, url, password):
        token = base64.b64encode(f"admin:{password}".encode()).decode()
        self.url = url
        self.headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        with urlopen(
            Request(f"{self.url}{path}", data=data, headers=self.headers), timeout=10
        ) as response:
            return json.load(response)

    def panels(self, uid, time_from="now-24h", replace=None):
        """Run every panel's first query and return its rows by panel title.

        `replace` is an (old, new) pair applied to each query text, for dashboard variables."""
        dashboard = self.request(f"/api/dashboards/uid/{uid}")["dashboard"]
        results = {}
        for panel in dashboard["panels"]:
            query = dict(panel["targets"][0], datasource=panel["datasource"])
            if replace:
                query["expr"] = query["expr"].replace(*replace)
            # The MySQL time macro truncates the end of the range to whole seconds.
            payload = {"queries": [query], "from": time_from, "to": "now+1m"}
            result = self.request("/api/ds/query", payload)["results"][query["refId"]]
            assert "error" not in result, (panel["title"], result)
            rows = []
            for frame in result.get("frames", []):
                fields = frame["schema"]["fields"]
                labels = [field.get("labels") or {} for field in fields]
                columns = [field["name"] for field in fields]
                for values in zip(*frame["data"]["values"], strict=True):
                    row = dict(zip(columns, values, strict=True))
                    for label in labels:
                        row.update(label)
                    rows.append(row)
            results[panel["title"]] = rows
        return results


def check_imports(grafana):
    results = grafana.panels("listings-imports")
    metrics = ("Fetched", "Saved", "Rejected", "Succeeded", "Failed")
    totals = {
        row["Source"]: tuple(row[m] for m in metrics) for row in results["Import totals by source"]
    }
    assert totals == {"olx": (2, 2, 0, 1, 0), "otodom": (6, 4, 2, 2, 1)}, totals

    runs = Counter(
        (row["Source"], row["Status"], row["Attempts"]) for row in results["Recent import runs"]
    )
    assert runs == Counter(
        {
            ("otodom", "succeeded", 1): 2,
            ("olx", "succeeded", 2): 1,
            ("otodom", "failed", 3): 1,
        }
    ), runs

    workers = {row["Worker"]: row["Runs"] for row in results["Runs by worker"]}
    assert workers == {"celery@worker-olx": 1, "celery@worker-otodom": 3}, workers


def check_data(grafana):
    results = grafana.panels("listings-data")
    assert results["Listings"][0]["Listings"] == 4, results["Listings"]
    assert results["Cross-listed pairs"][0]["Pairs"] == 1, results["Cross-listed pairs"]
    coverage = {
        row["Source"]: row["Listings"] for row in results["Listings and field coverage by source"]
    }
    assert coverage == {"olx": 2, "otodom": 2}, coverage
    # Tests import offline, so photo URLs are recorded but no file is stored.
    assert results["Photos stored"][0]["Photos"] == 0, results["Photos stored"]


def check_queues(grafana, timeout=60):
    """Prometheus scrapes every 10 seconds, so wait for both consumers to appear.

    A short range keeps the query step at seconds on a stack that has only just started."""
    deadline = time.monotonic() + timeout
    while True:
        rows = grafana.panels("listings-queues", "now-5m")["Workers online (consumers per queue)"]
        consumers = {row.get("queue"): row.get("Value") for row in rows}
        if consumers == {"listings.import.olx": 1, "listings.import.otodom": 1}:
            return
        if time.monotonic() > deadline:
            raise AssertionError(consumers)
        time.sleep(3)


def check_resources(grafana, timeout=90):
    """cAdvisor is scraped every 10 seconds, so wait until the database and the API show their memory.

    The project variable is replaced by a match for any Compose project."""
    deadline = time.monotonic() + timeout
    while True:
        results = grafana.panels(
            "listings-resources", "now-5m", replace=('="$project"', '=~".+"')
        )
        rows = results["Memory now"]
        services = {
            row.get("container_label_com_docker_compose_service") for row in rows if row.get("Value")
        }
        if {"api", "mysql"} <= services:
            return
        if time.monotonic() > deadline:
            raise AssertionError(services)
        time.sleep(3)


if __name__ == "__main__":
    grafana = Grafana(sys.argv[1].rstrip("/"), os.environ["GRAFANA_ADMIN_PASSWORD"])
    check_imports(grafana)
    check_data(grafana)
    check_queues(grafana)
    check_resources(grafana)
    print(
        "Grafana shows both sources and workers, retries, the terminal failure, data coverage, queue consumers, and container resources."
    )
