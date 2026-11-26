"""Generate the ClusterProof GPU Lab Grafana dashboard as a ConfigMap.

Usage: python3 lab/grafana/make-dashboard.py | kubectl apply -f -
Grafana's sidecar loads any ConfigMap labelled grafana_dashboard=1.
"""

import json

DS = {"type": "prometheus", "uid": "prometheus"}
SHORT_GPU = 'label_replace({q}, "n", "$1", "hostname", ".*-(worker[0-9]*)")'
SHORT_NODE = 'label_replace({q}, "n", "$1", "node", ".*-(worker[0-9]*)")'
GPU_NODES = 'on(node) group_left() kube_node_labels{label_nvidia_com_gpu_product!=""}'
SEL = '{hostname=~"$node"}'

_id = 0


def panel(kind, title, x, y, w, h, targets, **extra):
    global _id
    _id += 1
    p = {
        "id": _id,
        "type": kind,
        "title": title,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [],
    }
    for i, t in enumerate(targets):
        expr, legend = t if isinstance(t, tuple) else (t, "")
        p["targets"].append(
            {
                "refId": chr(65 + i),
                "datasource": DS,
                "expr": expr,
                "legendFormat": legend,
                "instant": kind in ("stat", "bargauge", "table"),
                "range": kind not in ("stat", "bargauge", "table"),
            }
        )
    p.update(extra)
    return p


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def stat(title, x, expr, unit="none", steps=((None, "green"),), desc=""):
    return panel(
        "stat",
        title,
        x,
        1,
        4,
        4,
        [expr],
        description=desc,
        fieldConfig={
            "defaults": {
                "unit": unit,
                "thresholds": thresholds(*steps),
                "color": {"mode": "thresholds"},
            },
            "overrides": [],
        },
        options={
            "colorMode": "background",
            "graphMode": "none",
            "textMode": "value",
            "reduceOptions": {"calcs": ["lastNotNull"]},
        },
    )


def row(title, y):
    global _id
    _id += 1
    return {
        "id": _id,
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1},
        "panels": [],
    }


def timeseries(title, x, y, w, h, targets, unit, steps=None, desc="", minv=None, maxv=None):
    custom = {"lineWidth": 1, "fillOpacity": 6, "showPoints": "never"}
    defaults = {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"}}
    if steps:
        custom["thresholdsStyle"] = {"mode": "line+area" if len(steps) > 2 else "line"}
        defaults["thresholds"] = thresholds(*steps)
    if minv is not None:
        defaults["min"] = minv
    if maxv is not None:
        defaults["max"] = maxv
    return panel(
        "timeseries",
        title,
        x,
        y,
        w,
        h,
        targets,
        description=desc,
        fieldConfig={"defaults": defaults, "overrides": []},
        options={
            "legend": {
                "displayMode": "table",
                "placement": "right",
                "calcs": ["lastNotNull", "max"],
                "sortBy": "Last *",
                "sortDesc": True,
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    )


def timeline(title, x, y, w, h, expr, mappings, desc=""):
    return panel(
        "state-timeline",
        title,
        x,
        y,
        w,
        h,
        [(expr, "{{n}}")],
        description=desc,
        fieldConfig={
            "defaults": {
                "mappings": mappings,
                "color": {"mode": "thresholds"},
                "thresholds": thresholds((None, "green"), (1, "red")),
                "custom": {"fillOpacity": 80, "lineWidth": 0},
            },
            "overrides": [],
        },
        options={
            "showValue": "never",
            "mergeValues": True,
            "rowHeight": 0.8,
            "legend": {"showLegend": False},
        },
    )


cordon = f"max by (n) ({SHORT_NODE.format(q=f'kube_node_spec_unschedulable * {GPU_NODES}')})"
failing = (
    "sum by (n) ("
    + SHORT_NODE.format(
        q='kube_node_status_condition{condition=~"Gpu.*",status="true",node=~".*worker.*"}'
    )
    + ")"
)

panels = [
    row("Cluster at a glance", 0),
    stat(
        "GPUs reporting",
        0,
        "count(DCGM_FI_DEV_GPU_TEMP_CELSIUS)",
        desc="Mock H100s exporting metrics through DCGM (8 per worker).",
    ),
    stat(
        "GPU nodes in service",
        4,
        f"count(kube_node_spec_unschedulable * {GPU_NODES} == 0) or vector(0)",
        steps=((None, "red"), (3, "green")),
        desc="GPU workers not cordoned.",
    ),
    stat(
        "Cordoned by NVSentinel",
        8,
        f"count(kube_node_spec_unschedulable * {GPU_NODES} == 1) or vector(0)",
        steps=((None, "green"), (1, "red")),
    ),
    stat(
        "Failing GPU checks",
        12,
        'count(kube_node_status_condition{condition=~"Gpu.*",status="true"} == 1) or vector(0)',
        steps=((None, "green"), (1, "red")),
        desc="NVSentinel node conditions currently True.",
    ),
    stat(
        "Hottest GPU",
        16,
        "max(DCGM_FI_DEV_GPU_TEMP_CELSIUS)",
        unit="celsius",
        steps=((None, "green"), (80, "yellow"), (87, "red")),
        desc="Hardware slowdown starts at 87 °C on H100 and 90 °C on B200.",
    ),
    stat(
        "GPU power draw",
        20,
        "sum(DCGM_FI_DEV_BOARD_POWER_WATTS)",
        unit="watt",
        steps=((None, "blue"),),
    ),
    row("NVSentinel", 5),
    timeline(
        "GPU node: in service or cordoned",
        0,
        6,
        9,
        6,
        cordon,
        [
            {
                "type": "value",
                "options": {
                    "0": {"text": "In service", "color": "green"},
                    "1": {"text": "Cordoned", "color": "red"},
                },
            }
        ],
    ),
    timeline(
        "Failing NVSentinel GPU checks",
        9,
        6,
        9,
        6,
        failing,
        [
            {"type": "value", "options": {"0": {"text": "Healthy", "color": "green"}}},
            {
                "type": "range",
                "options": {"from": 1, "to": 100, "result": {"text": "Failing", "color": "red"}},
            },
        ],
    ),
    panel(
        "table",
        "Failing checks now",
        18,
        6,
        6,
        6,
        [SHORT_NODE.format(q='kube_node_status_condition{condition=~"Gpu.*",status="true"} == 1')],
        transformations=[
            {"id": "labelsToFields", "options": {}},
            {
                "id": "organize",
                "options": {
                    "includeByName": {"n": True, "condition": True},
                    "renameByName": {"n": "node", "condition": "check"},
                },
            },
        ],
        options={"showHeader": True, "footer": {"show": False}},
        fieldConfig={"defaults": {"noValue": "None: all checks healthy"}, "overrides": []},
    ),
    row("GPU temperature", 12),
    timeseries(
        "GPU temperature (red line: 87 °C, H100 slowdown; B200 slows at 90 °C)",
        0,
        13,
        16,
        12,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_GPU_TEMP_CELSIUS{SEL}"), "{{n}} GPU {{gpu}}")],
        "celsius",
        steps=((None, "transparent"), (87, "red")),
    ),
    panel(
        "bargauge",
        "Temperature now, every GPU",
        16,
        13,
        8,
        12,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_GPU_TEMP_CELSIUS{SEL}"), "{{n}} · {{gpu}}")],
        fieldConfig={
            "defaults": {
                "unit": "celsius",
                "min": 30,
                "max": 110,
                "thresholds": thresholds((None, "green"), (80, "yellow"), (87, "red")),
                "color": {"mode": "thresholds"},
            },
            "overrides": [],
        },
        options={
            "displayMode": "lcd",
            "orientation": "horizontal",
            "showUnfilled": True,
            "valueMode": "color",
            "namePlacement": "left",
            "sizing": "manual",
            "minVizHeight": 10,
            "reduceOptions": {"calcs": ["lastNotNull"]},
        },
    ),
    row("Power and utilization", 25),
    timeseries(
        "Board power",
        0,
        26,
        12,
        9,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_BOARD_POWER_WATTS{SEL}"), "{{n}} GPU {{gpu}}")],
        "watt",
        steps=((None, "transparent"), (700, "red")),
        minv=0,
    ),
    timeseries(
        "GPU utilization",
        12,
        26,
        12,
        9,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_GPU_UTIL_RATIO{SEL}"), "{{n}} GPU {{gpu}}")],
        "percentunit",
        minv=0,
        maxv=1,
    ),
    row("Memory and clocks", 35),
    timeseries(
        "GPU memory used",
        0,
        36,
        8,
        8,
        [
            (
                SHORT_GPU.format(
                    q=f"DCGM_FI_DEV_FB_USED_BYTES{SEL} / DCGM_FI_DEV_FB_CAPACITY_BYTES{SEL}"
                ),
                "{{n}} GPU {{gpu}}",
            )
        ],
        "percentunit",
        minv=0,
        maxv=1,
    ),
    timeseries(
        "HBM memory temperature",
        8,
        36,
        8,
        8,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_MEMORY_TEMP_CELSIUS{SEL}"), "{{n}} GPU {{gpu}}")],
        "celsius",
    ),
    timeseries(
        "SM clock",
        16,
        36,
        8,
        8,
        [(SHORT_GPU.format(q=f"DCGM_FI_DEV_SM_CLOCK_HERTZ{SEL}"), "{{n}} GPU {{gpu}}")],
        "hertz",
    ),
]

dashboard = {
    "uid": "clusterproof-gpu-lab",
    "title": "ClusterProof GPU Lab",
    "description": "Mokka mock H100s on clusterproof-demo-cluster: DCGM metrics and NVSentinel state.",
    "tags": ["clusterproof", "gpu", "nvsentinel", "mokka"],
    "timezone": "browser",
    "refresh": "5s",
    "time": {"from": "now-15m", "to": "now"},
    "schemaVersion": 39,
    "editable": True,
    "templating": {
        "list": [
            {
                "name": "node",
                "label": "GPU node",
                "type": "query",
                "datasource": DS,
                "query": {
                    "query": "label_values(DCGM_FI_DEV_GPU_TEMP_CELSIUS, hostname)",
                    "refId": "node",
                },
                "definition": "label_values(DCGM_FI_DEV_GPU_TEMP_CELSIUS, hostname)",
                # Show "worker2" in the dropdown but filter on the full node name.
                "regex": "/(?<value>.*-(?<text>worker[0-9]*))/",
                "multi": True,
                "includeAll": True,
                "current": {"text": "All", "value": "$__all"},
                "allValue": ".*",
                "refresh": 2,
                "sort": 1,
            }
        ]
    },
    "panels": panels,
}

body = json.dumps(dashboard, indent=1)
print(
    "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: clusterproof-gpu-lab-dashboard\n"
    '  namespace: monitoring\n  labels:\n    grafana_dashboard: "1"\ndata:\n'
    "  clusterproof-gpu-lab.json: |\n" + "\n".join("    " + line for line in body.splitlines())
)
