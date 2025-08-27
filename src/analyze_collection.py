import json
import os
import re
from collections import defaultdict

# Definir las rutas (deben coincidir con las usadas en main.py)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
COLLECTION_PATH = os.path.join(OUTPUT_DIR, "coleccion_generada.json")
REPORT_PATH = os.path.join(OUTPUT_DIR, "parametros_a_investigar.json")  # ¡Cambiado a JSON!

# Patrones para identificar valores "placeholder" o genéricos
GENERIC_UUID_PATTERN = re.compile(r"3fa85f64-5717-4562-b3fc-2c963f66afa6", re.IGNORECASE)
GENERIC_EMAIL_PATTERN = re.compile(r"user@example\.com", re.IGNORECASE)
GENERIC_STRING_PLACEHOLDERS = ["string", "example", "value", "string_value"]
GENERIC_NUMBER_PLACEHOLDERS = [0, 1, 999, 1000]  # Para IDs, cantidades, etc.
GENERIC_INVALID_STRINGS = ["xxxxxxx", "invalid_uuid", "invalid_value", "error_test"]  # Añadido para negativos


def generate_placeholder_value(param_key, current_value, is_negative_scenario=False):
    """Genera un placeholder más apropiado basado en el nombre y el valor actual,
    distinguiendo entre escenarios positivos y negativos.
    """
    if is_negative_scenario:
        # Para escenarios negativos, sugerir valores para provocar un 400
        if GENERIC_UUID_PATTERN.search(str(current_value)) or "uuid" in param_key.lower() or "id" in param_key.lower():
            return "{{REEMPLAZAR_CON_UUID_INVALIDO}}"  # Ej: formato incorrecto
        if "id" in param_key.lower() or isinstance(current_value, (int, float)):
            return "{{REEMPLAZAR_CON_NUMERO_INVALIDO}}"  # Ej: "abc", número fuera de rango
        if "boolean" in param_key.lower():
            return "{{REEMPLAZAR_CON_BOOLEANO_INVALIDO}}"  # Ej: "not_a_boolean"
        if "email" in param_key.lower():
            return "{{REEMPLAZAR_CON_EMAIL_INVALIDO}}"  # Ej: "invalid@email"
        if isinstance(current_value, str) and current_value.lower() in GENERIC_INVALID_STRINGS:
            return "{{REEMPLAZAR_CON_VALOR_INVALIDO}}"  # Usar placeholder genérico para string inválido
        return "{{REEMPLAZAR_CON_VALOR_INVALIDO}}"  # Placeholder por defecto para string inválido
    else:
        # Para escenarios positivos, sugerir valores reales y válidos
        if GENERIC_UUID_PATTERN.search(str(current_value)) or "uuid" in param_key.lower() or "id" in param_key.lower():
            return "{{REEMPLAZAR_CON_UUID_REAL}}"
        if "id" in param_key.lower() or isinstance(current_value, (int, float)):
            return "{{REEMPLAZAR_CON_ID_REAL}}"
        if "boolean" in param_key.lower():
            return "{{REEMPLAZAR_CON_BOOLEANO_REAL}}"
        if "email" in param_key.lower():
            return "{{REEMPLAZAR_CON_EMAIL_REAL}}"
        return "{{REEMPLAZAR_CON_VALOR_REAL}}"


def analyze_collection_for_params(collection_data):
    """
    Analiza la colección de Postman y extrae parámetros que necesitan ser investigados,
    generando placeholders para su edición y asegurando que cada escenario con
    un placeholder tenga una entrada.
    """
    # Usamos una lista para mantener el orden y permitir duplicados si son de escenarios diferentes
    investigation_params = []
    # Para evitar añadir el mismo parámetro para el mismo escenario múltiples veces si el LLM lo repite
    processed_scenarios_and_params = set()

    def extract_from_item(item, parent_path=""):
        item_name = item.get('name', 'Unnamed Item')
        current_path = f"{parent_path}/{item_name}" if parent_path else item_name

        is_negative_scenario = "negativo" in item_name.lower()  # Heurística para detectar escenarios negativos

        if "item" in item:  # Es una carpeta
            for sub_item in item["item"]:
                extract_from_item(sub_item, current_path)
        elif "request" in item:  # Es una solicitud
            request = item["request"]
            method = request.get("method", "UNKNOWN")

            raw_url = ""
            # Determinar la URL raw, manejando si 'url' es un string o un objeto
            if isinstance(request.get('url'), dict):
                raw_url = request['url'].get('raw', item_name)
            elif isinstance(request.get('url'), str):
                raw_url = request['url']
            else:
                raw_url = item_name  # Fallback si no se encuentra URL

            endpoint_identifier = f"{method} {raw_url.split('?')[0].split('{', 1)[0].strip() if '{' in raw_url else raw_url.split('?')[0].strip()}"  # Quitar query params y variables de path para el identificador base

            # --- Parámetros de Query ---
            if isinstance(request.get('url'), dict) and "query" in request["url"]:
                for q_param in request["url"]["query"]:
                    param_key = q_param.get("key")
                    current_value = q_param.get("value", "")

                    if param_key and (
                            current_value == "" or (is_negative_scenario and current_value in GENERIC_INVALID_STRINGS)):
                        unique_id = f"{item_name}|Query|{param_key}"
                        if unique_id not in processed_scenarios_and_params:
                            investigation_params.append({
                                "endpoint": endpoint_identifier,
                                "scenario_name": item_name,
                                "type": "Query Parameter",
                                "name": param_key,
                                "value": generate_placeholder_value(param_key, current_value, is_negative_scenario),
                                "original_value_in_collection": current_value
                            })
                            processed_scenarios_and_params.add(unique_id)

            # --- Parámetros de Path ---
            # Se analiza tanto el 'raw_url' como los 'path_segments' si existen.

            # 1. Buscar placeholders de Postman en los path segments si la URL es un objeto
            if isinstance(request.get('url'), dict) and "path" in request['url']:
                path_segments = request['url'].get("path", [])
                for segment in path_segments:
                    if isinstance(segment, str) and segment.startswith("{{") and segment.endswith("}}"):
                        param_name_clean = segment.strip("{}")
                        unique_id = f"{item_name}|Path (Variable Postman)|{param_name_clean}"
                        if unique_id not in processed_scenarios_and_params:
                            investigation_params.append({
                                "endpoint": endpoint_identifier,
                                "scenario_name": item_name,
                                "type": "Path Parameter (Variable Postman)",
                                "name": param_name_clean,
                                "value": generate_placeholder_value(param_name_clean, segment, is_negative_scenario),
                                "original_value_in_collection": segment
                            })
                            processed_scenarios_and_params.add(unique_id)

            # 2. Buscar UUIDs genéricos o valores numéricos de ejemplo en el raw_url (limpiado de {{baseUrl}})
            clean_url_for_analysis = raw_url
            if "{{baseUrl}}" in clean_url_for_analysis:
                clean_url_for_analysis = clean_url_for_analysis.split("{{baseUrl}}", 1)[1]

            uuid_matches = list(GENERIC_UUID_PATTERN.finditer(clean_url_for_analysis))
            for match in uuid_matches:
                uuid_val = match.group(0)
                unique_id = f"{item_name}|Path (UUID)|{uuid_val}"
                if unique_id not in processed_scenarios_and_params:
                    investigation_params.append({
                        "endpoint": endpoint_identifier,
                        "scenario_name": item_name,
                        "type": "Path Parameter (UUID)",
                        "name": f"UUID en URL: '{uuid_val}'",
                        "value": generate_placeholder_value("uuid", uuid_val, is_negative_scenario),
                        "original_value_in_collection": uuid_val
                    })
                    processed_scenarios_and_params.add(unique_id)

            # Buscar IDs numéricos que parecen placeholders
            numeric_id_pattern = r"/(?P<id>\d{2,})($|/)"  # ID de al menos 2 dígitos
            numeric_id_matches = list(re.finditer(numeric_id_pattern, clean_url_for_analysis))
            for match in numeric_id_matches:
                num_id = match.group("id")
                unique_id = f"{item_name}|Path (Numérico)|{num_id}"
                if unique_id not in processed_scenarios_and_params:
                    investigation_params.append({
                        "endpoint": endpoint_identifier,
                        "scenario_name": item_name,
                        "type": "Path Parameter (Numérico)",
                        "name": f"ID en URL: '{num_id}'",
                        "value": generate_placeholder_value("id", num_id, is_negative_scenario),
                        "original_value_in_collection": num_id
                    })
                    processed_scenarios_and_params.add(unique_id)

            # --- Parámetros de Body (para POST/PUT/PATCH) ---
            if method in ["POST", "PUT", "PATCH"] and "body" in request and request["body"].get("mode") == "raw":
                try:
                    body_content = json.loads(request["body"]["raw"])

                    def check_body_params(obj, path_prefix=""):
                        if isinstance(obj, dict):
                            for key, value in obj.items():
                                current_body_path = f"{path_prefix}.{key}" if path_prefix else key

                                is_placeholder = False
                                param_type = ""
                                placeholder_value = ""

                                if isinstance(value, str):
                                    if GENERIC_UUID_PATTERN.search(value):
                                        is_placeholder = True
                                        param_type = "Body Parameter (UUID)"
                                    elif GENERIC_EMAIL_PATTERN.search(value):
                                        is_placeholder = True
                                        param_type = "Body Parameter (Email)"
                                    elif value.lower() in GENERIC_STRING_PLACEHOLDERS:
                                        is_placeholder = True
                                        param_type = "Body Parameter (String Placeholder)"
                                    elif is_negative_scenario and value.lower() in GENERIC_INVALID_STRINGS:
                                        is_placeholder = True
                                        param_type = "Body Parameter (Invalid String Placeholder)"
                                elif isinstance(value, (int, float)) and value in GENERIC_NUMBER_PLACEHOLDERS:
                                    is_placeholder = True
                                    param_type = "Body Parameter (Numeric Placeholder)"

                                if is_placeholder:
                                    unique_id = f"{item_name}|{param_type}|{current_body_path}"
                                    if unique_id not in processed_scenarios_and_params:
                                        investigation_params.append({
                                            "endpoint": endpoint_identifier,
                                            "scenario_name": item_name,
                                            "type": param_type,
                                            "name": current_body_path,
                                            "value": generate_placeholder_value(key, value, is_negative_scenario),
                                            "original_value_in_collection": value
                                        })
                                        processed_scenarios_and_params.add(unique_id)

                                # Recursividad
                                if isinstance(value, (dict, list)):
                                    check_body_params(value, current_body_path)
                        elif isinstance(obj, list):
                            for i, item_val in enumerate(obj):
                                check_body_params(item_val, f"{path_prefix}[{i}]")

                    check_body_params(body_content)

                except json.JSONDecodeError:
                    pass  # El body no es JSON, no lo analizamos de esta forma

    for item in collection_data.get("item", []):
        extract_from_item(item)

    # investigation_params ya es una lista de diccionarios
    return investigation_params


def main():
    if not os.path.exists(COLLECTION_PATH):
        print(f"❌ Error: No se encontró la colección de Postman en '{COLLECTION_PATH}'.")
        print("Asegúrate de ejecutar 'main.py' primero para generar la colección.")
        return

    try:
        with open(COLLECTION_PATH, "r", encoding="utf-8") as f:
            collection_data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"❌ Error al leer o parsear la colección de Postman como JSON: {e}")
        return
    except Exception as e:
        print(f"❌ Error inesperado al cargar la colección: {e}")
        return

    print(f"🔎 Analizando la colección de Postman en '{COLLECTION_PATH}' para generar el reporte de investigación...")
    investigation_list = analyze_collection_for_params(collection_data)

    if not investigation_list:
        print("✅ No se encontraron parámetros que requieran investigación manual significativa.")
        # Generar un archivo JSON vacío si no hay parámetros
        with open(REPORT_PATH, "w", encoding="utf-8") as f:
            json.dump({"parameters_to_investigate": []}, f, indent=2, ensure_ascii=False)
        return

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        # Envolver la lista en un objeto para un JSON más robusto
        json.dump({"parameters_to_investigate": investigation_list}, f, indent=2, ensure_ascii=False)

    print(f"\n📝 Reporte de parámetros a investigar generado en: {REPORT_PATH}")
    print(
        "Edita este archivo JSON para especificar los valores reales y luego usa otro script para actualizar la colección.")


if __name__ == "__main__":
    main()