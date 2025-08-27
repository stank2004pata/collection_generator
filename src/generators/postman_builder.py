import json
import re
import os
from test_generator import generar_tests
from test_generator import generar_tests
from schema_utils import resolve_schema

def generar_request_pos_neg(path, method, details):
    """
    Genera dos requests (positivo y negativo) para un endpoint.
    """
    method_upper = method.upper()
    summary = details.get("summary", f"{method_upper} {path}")
    params = details.get("parameters", [])
    request_items = []
    # ----------------------
    # Schema positivo (200)
    # ----------------------
    schema_200 = resolve_schema(
        details.get("responses", {})
        .get("200", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema", {}),
        swagger  # 👈 pasamos el swagger completo para resolver $ref
    )

    # ----------------------
    # Request positivo
    # ----------------------
    positivo = {
        "name": f"{summary} [Positivo]",
        "request": {
            "auth": {
                "type": "bearer",
                "bearer": [
                    {"key": "token", "value": "{{token}}", "type": "string"}
                ]
            },
            "method": method_upper,
            "header": [
                {"key": "Content-Type", "value": "application/json"},
                {"key": "Accept", "value": "application/json"}
            ],
            "url": {
                "raw": "{{baseUrl}}" + path,
                "host": ["{{baseUrl}}"],
                "path": path.strip("/").split("/")
            }
        },
        "event": [
            {
                "listen": "test",
                "script": {
                    "exec": generar_tests(schema_200, status_code=200, negativo=False),
                    "type": "text/javascript"
                }
            }
        ]
    }

    # agregar query params en positivo
    query_params = []
    for p in params:
        if p.get("in") == "query":
            query_params.append({"key": p["name"], "value": ""})
    if query_params:
        positivo["request"]["url"]["query"] = query_params

    request_items.append(positivo)

    # ----------------------
    # Schema negativo (400)
    # ----------------------
    schema_400 = resolve_schema(
        details.get("responses", {})
        .get("400", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema", {}),
        swagger
    )
    # ----------------------
    # Request negativo
    # ----------------------
    negativo = {
        "name": f"{summary} [Negativo]",
        "request": {
            "auth": {
                "type": "bearer",
                "bearer": [
                    {"key": "token", "value": "{{token}}", "type": "string"}
                ]
            },
            "method": method_upper,
            "header": [
                {"key": "Content-Type", "value": "application/json"},
                {"key": "Accept", "value": "application/json"}
            ],
            "url": {
                "raw": "{{baseUrl}}" + path,
                "host": ["{{baseUrl}}"],
                "path": path.strip("/").split("/")
            }
        },
        "event": [
            {
                "listen": "test",
                "script": {
                    "exec": generar_tests(schema_400, status_code=400, negativo=True),
                    "type": "text/javascript"
                }
            }
        ]
    }

    # caso negativo: si hay query params → meter valor inválido
    if query_params:
        for q in query_params:
            q["value"] = "xxxxxxx"
        negativo["request"]["url"]["query"] = query_params
    else:
        # si no hay params, usar método inválido
        negativo["request"]["method"] = "PATCH"

    request_items.append(negativo)

    return request_items


def construir_coleccion(swagger_json):
    """
    Construye la colección Postman desde el swagger.json
    """
    coleccion = {
        "info": {
            "name": swagger_json.get("info", {}).get("title", "API Name"),
            "version": swagger_json.get("info", {}).get("version", "1.0"),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
        },
        "item": []
    }

    # 0-Auth (único)
    auth_folder = {
        "name": "0-Auth",
        "item": [
            {
                "name": "SignIn",
                "request": {
                    "method": "POST",
                    "header": [
                        {"key": "Content-Type", "value": "application/json"},
                        {"key": "Accept", "value": "application/json"}
                    ],
                    "body": {
                        "mode": "raw",
                        "raw": json.dumps({
                            "email": "uno@uno.com",
                            "password": "Hola1234-"
                        }, indent=2)
                    },
                    "url": {
                        "raw": "https://quality.farmatouch.com/core-security-backend/api/v1/Autentication/SignIn",
                        "protocol": "https",
                        "host": [
                            "quality",
                            "farmatouch",
                            "com"
                        ],
                        "path": [
                            "core-security-backend",
                            "api",
                            "v1",
                            "Autentication",
                            "SignIn"
                        ]
                    }
                },
                "response": [],
                "event": [
                    {
                        "listen": "test",
                        "script": {
                            "exec": [
                                "pm.test(\"Status code is 200\", () => {",
                                "    pm.expect(pm.response.code).to.eql(200);",
                                "});",
                                "",
                                "let response = pm.response.json();",
                                "if (response.token) {",
                                "    pm.environment.set(\"token\", response.token);",
                                "    console.log(\"Token saved:\", response.token);",
                                "} else {",
                                "    console.warn(\"Token not found in response.\");",
                                "}"
                            ],
                            "type": "text/javascript"
                        }
                    }
                ]
            }
        ]
    }

    coleccion["item"].append(auth_folder)

    # recorrer paths
    for path, methods in swagger_json.get("paths", {}).items():
        # usar el primer tag si existe, sino "Misc"
        for method, details in methods.items():
            tags = details.get("tags", ["Misc"])
            folder_name = tags[0]

            folder = next((f for f in coleccion["item"] if f["name"] == folder_name), None)
            if not folder:
                folder = {"name": folder_name, "item": []}
                coleccion["item"].append(folder)

            folder["item"].extend(generar_request_pos_neg(path, method, details))

    return coleccion
