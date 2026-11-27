"""Verify the provisioned dashboard after one fixture test run on a fresh stack."""

import base64
import json
import os
import sys
from collections import Counter
from urllib.request import Request, urlopen


def check_dashboard(url, password):
    token = base64.b64encode(f"admin:{password}".encode()).decode()
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def request(path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        with urlopen(Request(f"{url}{path}", data=data, headers=headers), timeout=10) as response:
            return json.load(response)

    dashboard = request("/api/dashboards/uid/listings-imports")["dashboard"]
    results = {}
    for panel in dashboard["panels"]:
        query = dict(panel["targets"][0], datasource=panel["datasource"])
        # The MySQL time macro truncates the end of the range to whole seconds.
        payload = {"queries": [query], "from": "now-24h", "to": "now+1m"}
        result = request("/api/ds/query", payload)["results"][query["refId"]]
        assert "error" not in result, result
        frame = result["frames"][0]
        columns = [field["name"] for field in frame["schema"]["fields"]]
        results[panel["title"]] = [
            dict(zip(columns, values, strict=True))
            for values in zip(*frame["data"]["values"], strict=True)
        ]

    metrics = ("Fetched", "Saved", "Rejected", "Succeeded", "Failed")
    totals = {
        row["Source"]: tuple(row[metric] for metric in metrics)
        for row in results["Import totals by source"]
    }
    assert totals == {"sample-a": (6, 4, 2, 2, 1), "sample-b": (2, 2, 0, 1, 0)}, totals

    runs = Counter((row["Source"], row["Status"], row["Attempts"]) for row in results["Recent import runs"])
    assert runs == Counter({
        ("sample-a", "succeeded", 1): 2,
        ("sample-b", "succeeded", 2): 1,
        ("sample-a", "failed", 3): 1,
    }), runs
    print("Grafana displays counts for both sources, the recovery after a retry, and the terminal failure.")


if __name__ == "__main__":
    check_dashboard(sys.argv[1].rstrip("/"), os.environ["GRAFANA_ADMIN_PASSWORD"])
