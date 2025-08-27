import copy

def resolve_ref(ref, swagger, visited=None):
    """
    Resuelve un $ref dentro del swagger.
    Evita ciclos con 'visited'.
    """
    if visited is None:
        visited = set()

    if ref in visited:
        return {}
    visited.add(ref)

    if ref.startswith("#/components/schemas/"):
        name = ref.split("/")[-1]
        return copy.deepcopy(swagger.get("components", {}).get("schemas", {}).get(name, {}))
    elif ref.startswith("#/definitions/"):
        name = ref.split("/")[-1]
        return copy.deepcopy(swagger.get("definitions", {}).get(name, {}))
    else:
        return {}


def resolve_schema(schema, swagger, visited=None):
    """
    Resuelve un schema recursivamente:
    - $ref
    - allOf, oneOf, anyOf
    - evita ciclos
    """
    if visited is None:
        visited = set()

    if not schema:
        return {}

    # Si hay $ref
    if "$ref" in schema:
        resolved = resolve_ref(schema["$ref"], swagger, visited)
        return resolve_schema(resolved, swagger, visited)

    # allOf → merge de schemas
    if "allOf" in schema:
        merged = {}
        for subschema in schema["allOf"]:
            merged.update(resolve_schema(subschema, swagger, visited))
        return merged

    # oneOf → tomar el primero (simplificación)
    if "oneOf" in schema:
        return resolve_schema(schema["oneOf"][0], swagger, visited)

    # anyOf → tomar el primero (simplificación)
    if "anyOf" in schema:
        return resolve_schema(schema["anyOf"][0], swagger, visited)

    # Si es objeto con propiedades
    if schema.get("type") == "object":
        resolved_props = {}
        for prop, subschema in schema.get("properties", {}).items():
            resolved_props[prop] = resolve_schema(subschema, swagger, visited)
        new_schema = copy.deepcopy(schema)
        new_schema["properties"] = resolved_props
        return new_schema

    # Si es array
    if schema.get("type") == "array" and "items" in schema:
        new_schema = copy.deepcopy(schema)
        new_schema["items"] = resolve_schema(schema["items"], swagger, visited)
        return new_schema

    return schema
