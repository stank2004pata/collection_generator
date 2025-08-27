import re


def js_type(schema_type):
    """
    Convierte tipos Swagger/OpenAPI a tipos esperados en Chai.
    """
    mapping = {
        "string": "string",
        "integer": "number",
        "number": "number",
        "boolean": "boolean",
        "array": "array",
        "object": "object"
    }
    return mapping.get(schema_type, "object")


def generar_tests(schema, status_code=200, negativo=False):
    """
    Genera código JavaScript de tests dinámicos en Postman.
    - schema: diccionario con el JSON Schema del response
    - status_code: esperado (200, 400, etc.)
    - negativo: si es test negativo
    """
    tests = []

    # Validar status code
    if negativo:
        tests.append(f"pm.test(\"Status code is {status_code}\", function () {{")
        tests.append(f"    pm.response.to.have.status({status_code});")
        tests.append("});")
    else:
        tests.append(f"pm.test(\"Status code is {status_code}\", function () {{")
        tests.append(f"    pm.response.to.have.status({status_code});")
        tests.append("});")

    # Validar estructura solo en positivos
    if not negativo and schema:
        tests.append("pm.test(\"Validar estructura y tipos\", function () {")
        tests.append("    let jsonData = pm.response.json();")
        tests.append("    pm.expect(jsonData).to.be.an(\"object\");")
        tests.extend(_generar_validaciones(schema, "jsonData"))
        tests.append("});")

    return tests


def _generar_validaciones(schema, var_name, visited=None):
    """
    Recursivo: genera validaciones dinámicas de propiedades.
    """
    if visited is None:
        visited = set()

    lines = []

    schema_type = schema.get("type", "object")
    if "$ref" in schema:
        # evitar ciclos
        ref = schema["$ref"]
        if ref in visited:
            return []
        visited.add(ref)

    if schema_type == "object":
        props = schema.get("properties", {})
        for prop, prop_schema in props.items():
            js_t = js_type(prop_schema.get("type", "object"))
            lines.append(f"    if ({var_name}.hasOwnProperty('{prop}')) pm.expect({var_name}.{prop}).to.be.a(\"{js_t}\");")

            # si es objeto anidado
            if prop_schema.get("type") == "object":
                lines.extend(_generar_validaciones(prop_schema, f"{var_name}.{prop}", visited))
            # si es array
            if prop_schema.get("type") == "array":
                items = prop_schema.get("items", {})
                lines.append(f"    if ({var_name}.{prop}.length > 0) {{")
                lines.extend(_generar_validaciones(items, f"{var_name}.{prop}[0]", visited))
                lines.append("    }")

    return lines
