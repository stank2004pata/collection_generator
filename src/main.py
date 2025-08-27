import os
import json
import re
import time
import requests
import google.generativeai as genai
import glob
from dotenv import load_dotenv
from jsonschema import validate, ValidationError

# -------------------------------
# Cargar variables de entorno
# -------------------------------
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("No se encontró GEMINI_API_KEY en el archivo .env")

genai.configure(api_key=GEMINI_API_KEY)

# -------------------------------
# Constantes y Rutas (CORREGIDO)
# -------------------------------
# Sube dos niveles desde main.py (src -> APITestGenerator) para encontrar el directorio raíz.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
PROMPT_PATH = os.path.join(INPUT_DIR, "prompt.txt")
OUTPUT_PATH = os.path.join(OUTPUT_DIR, "coleccion_generada.json")
POSTMAN_SCHEMA_URL = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
MAX_RETRIES = 3
BATCH_SIZE = 2 # Lotes de 2 endpoints

# -------------------------------
# Templates de Prompts Mejorados
# -------------------------------
API_PROMPT_TEMPLATE = """
Tu tarea es generar un array JSON de items para una colección de Postman v2.1.
Sigue las instrucciones generales y utiliza el fragmento de Swagger proporcionado.

<INSTRUCCIONES_GENERALES>
{general_instructions}
</INSTRUCCIONES_GENERALES>

<FRAGMENTO_SWAGGER>
{swagger_chunk_with_components}
</FRAGMENTO_SWAGGER>

<REGLAS_DE_SALIDA>
1. Tu única salida debe ser un array JSON `[...]`.
2. No incluyas texto introductorio, explicaciones, ni bloques de código markdown como ```json.
3. La respuesta debe ser un JSON completo y válido, empezando con `[` y terminando con `]`.
</REGLAS_DE_SALIDA>
"""

CORRECTION_PROMPT_TEMPLATE = """
La respuesta anterior que generaste contenía un JSON inválido. El error fue:
`{error_message}`

El JSON defectuoso es:
<JSON_INVALIDO>
{invalid_json}
</JSON_INVALIDO>

Por favor, revisa y corrige la sintaxis del JSON. Devuelve únicamente el array JSON completo y corregido, sin ningún texto adicional.
"""


# -------------------------------
# Funciones Auxiliares
# -------------------------------

def leer_archivo(ruta):
    """Lee un archivo y devuelve su contenido."""
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        print(f"Error: No se encontró el archivo en la ruta {ruta}")
        return None
    except Exception as e:
        print(f"Error leyendo el archivo {ruta}: {e}")
        return None


def encontrar_swagger_file():
    """Busca y devuelve la ruta del primer archivo .json en el directorio de entrada."""
    json_files = glob.glob(os.path.join(INPUT_DIR, "*.json"))
    if not json_files:
        raise FileNotFoundError("No se encontró ningún archivo JSON en el directorio 'input'.")

    # --- INICIO DE LA CORRECCIÓN ---
    # 1. Seleccionamos el primer archivo encontrado en la lista.
    swagger_path = json_files[0]

    # 2. Usamos la variable swagger_path (que es un string) en lugar de la lista json_files.
    print(f"✅ Archivo Swagger encontrado: {os.path.basename(swagger_path)}")

    # 3. Devolvemos la ruta como string, no como lista.
    return swagger_path
    # --- FIN DE LA CORRECCIÓN ---


def dividir_lotes(items_dict, tamaño):
    """Divide un diccionario en lotes de un tamaño específico."""
    items_list = list(items_dict.items())
    for i in range(0, len(items_list), tamaño):
        yield dict(items_list[i:i + tamaño])


def find_relevant_components(lote_endpoints, full_swagger):
    """Encuentra y extrae todos los componentes ($ref) necesarios para un lote de endpoints."""
    all_components = full_swagger.get("components", {})
    all_definitions = full_swagger.get("definitions", {})  # Para compatibilidad con Swagger 2.0

    refs_to_process = set(re.findall(r'"\$ref":\s*"(.*?)"', json.dumps(lote_endpoints)))
    found_refs = set()

    while refs_to_process:
        ref = refs_to_process.pop()
        if ref in found_refs:
            continue

        found_refs.add(ref)
        try:
            parts = ref.split('/')[1:]
            current_level = full_swagger
            for part in parts:
                current_level = current_level[part]

            component_str = json.dumps(current_level)
            new_refs = set(re.findall(r'"\$ref":\s*"(.*?)"', component_str))
            refs_to_process.update(new_refs - found_refs)

        except (KeyError, TypeError, IndexError):
            # Ignorar refs rotos o que no se pueden resolver en el contexto actual
            pass

    relevant_components = {"schemas": {}}
    for ref in found_refs:
        if ref.startswith("#/components/schemas/"):
            schema_name = ref.split('/')[-1]
            if schema_name in all_components.get("schemas", {}):
                relevant_components["schemas"][schema_name] = all_components["schemas"][schema_name]
        elif ref.startswith("#/definitions/"):
            schema_name = ref.split('/')[-1]
            if schema_name in all_definitions:
                if "definitions" not in relevant_components:
                    relevant_components["definitions"] = {}
                relevant_components["definitions"][schema_name] = all_definitions[schema_name]

    return relevant_components


def parsear_json_robusto(texto):
    """Intenta extraer y parsear un array JSON de una cadena, incluso si está rodeada de texto."""
    match_arr = re.search(r'\[.*\]', texto, re.DOTALL)
    if not match_arr:
        raise ValueError("No se encontró ningún array JSON `[...]` en la respuesta.")

    json_str = match_arr.group(0)
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        # Pasa la cadena JSON inválida junto con el error para la corrección.
        raise json.JSONDecodeError(msg=e.msg, doc=json_str, pos=e.pos)


def get_base_collection():
    """Crea la estructura base de la colección de Postman con el item de autenticación."""
    return {
        "info": {
            "name": "Colección Generada por IA",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
        },
        "item": [
            {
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
                                "raw": json.dumps({"email": "uno@uno.com", "password": "Hola1234-"}, indent=2)
                            },
                            "url": {
                                "raw": "{{baseUrlSecurity}}/api/v1/Autentication/SignIn",
                                "host": ["{{baseUrlSecurity}}"],
                                "path": ["api", "v1", "Autentication", "SignIn"]
                            }
                        },
                        "event": [{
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
                                    "    console.log(\"Token guardado\");",
                                    "} else {",
                                    "    console.warn(\"Token no encontrado en la respuesta.\");",
                                    "}"
                                ], "type": "text/javascript"
                            }
                        }]
                    }
                ]
            }
        ]
    }


# -------------------------------
# Funciones Principales
# -------------------------------

def generate_from_llm(model, prompt_text):
    """Envía un prompt al modelo Gemini y devuelve la respuesta."""
    try:
        response = model.generate_content(
            prompt_text,
            generation_config=genai.types.GenerationConfig(
                temperature=0.0,
                max_output_tokens=8192  # Aumentado por si acaso
            )
        )
        return response.text.strip()
    except Exception as e:
        print(f"🔥 Error en la llamada a la API de Gemini: {e}")
        return None


def process_batch(lote, full_swagger, prompt_content, model):
    """Procesa un lote de endpoints, incluyendo la lógica de reintentos y auto-corrección."""
    for intento in range(1, MAX_RETRIES + 1):
        print(f"  Intento {intento}/{MAX_RETRIES}...")
        try:
            relevant_components = find_relevant_components(lote, full_swagger)
            swagger_chunk = {"paths": lote, "components": relevant_components}
            prompt_final_lote = API_PROMPT_TEMPLATE.format(
                general_instructions=prompt_content,
                swagger_chunk_with_components=json.dumps(swagger_chunk, indent=2)
            )

            contenido_respuesta = generate_from_llm(model, prompt_final_lote)
            if not contenido_respuesta:
                continue  # Reintentar si la API falló

            lote_json = parsear_json_robusto(contenido_respuesta)

            if not isinstance(lote_json, list):
                raise TypeError("La respuesta parseada no es un array.")

            print(f"  ✅ Lote procesado correctamente. {len(lote_json)} items generados.")
            return lote_json

        except json.JSONDecodeError as e:
            print(f"  ⚠️ Error de parseo JSON: {e.msg}")
            print("  🔧 Intentando auto-corrección con el LLM...")

            invalid_json_str = e.doc
            correction_prompt = CORRECTION_PROMPT_TEMPLATE.format(
                error_message=e.msg,
                invalid_json=invalid_json_str
            )

            corrected_content = generate_from_llm(model, correction_prompt)
            if not corrected_content:
                continue

            try:
                lote_json = parsear_json_robusto(corrected_content)
                if not isinstance(lote_json, list):
                    raise TypeError("La respuesta corregida tampoco es un array.")

                print(f"  ✅ Auto-corrección exitosa. {len(lote_json)} items agregados.")
                return lote_json
            except (ValueError, json.JSONDecodeError, TypeError) as correction_e:
                print(f"  🔥 La auto-corrección falló: {correction_e}")
                time.sleep(5)

        except Exception as e:
            print(f"  🔥 Error inesperado en el procesamiento del lote: {e}")
            time.sleep(5)

    return None


def main():
    """Función principal del script."""
    # --- Carga y validación de archivos ---
    swagger_path = encontrar_swagger_file()
    swagger_content = leer_archivo(swagger_path)
    prompt_content = leer_archivo(PROMPT_PATH)

    if not swagger_content or not prompt_content:
        print("❌ Abortando. No se pudo leer el archivo Swagger o el Prompt.")
        return

    try:
        swagger_json = json.loads(swagger_content)
    except json.JSONDecodeError as e:
        print(f"❌ El archivo Swagger no es un JSON válido: {e}")
        return

    endpoints = swagger_json.get("paths", {})
    if not endpoints:
        print("❌ No se encontraron 'paths' (endpoints) en el archivo Swagger.")
        return

    # --- Procesamiento ---
    lotes = list(dividir_lotes(endpoints, BATCH_SIZE))
    print(f"Swagger dividido en {len(lotes)} lotes de tamaño {BATCH_SIZE}.")

    coleccion_final = get_base_collection()
    info = swagger_json.get("info", {})
    coleccion_final["info"]["name"] = f"{info.get('title', 'API Collection')} (Generada por IA)"
    coleccion_final["info"]["version"] = info.get("version", "1.0.0")

    model = genai.GenerativeModel('gemini-1.5-pro-latest')
    failed_lots = []

    for idx, lote in enumerate(lotes, start=1):
        print(f"\n--- Procesando lote {idx}/{len(lotes)} ---")
        items_generados = process_batch(lote, swagger_json, prompt_content, model)

        if items_generados:
            coleccion_final["item"].extend(items_generados)
        else:
            print(f"❌ Lote {idx} falló después de {MAX_RETRIES} intentos y será OMITIDO.")
            failed_lots.append(idx)

    # --- Validación y guardado final ---
    if failed_lots:
        print("\n--- RESUMEN ---")
        print("El proceso finalizó, pero los siguientes lotes no pudieron ser generados:")
        print(f"Lotes fallidos: {', '.join(map(str, failed_lots))}")

    print("\n🔎 Validando la estructura final de la colección...")
    try:
        # CORRECCIÓN: Se usa la URL en texto plano y se manejan errores de red.
        response = requests.get(POSTMAN_SCHEMA_URL)
        response.raise_for_status()  # Lanza un error si la petición no fue exitosa (ej. 404, 500)
        schema = response.json()
        validate(instance=coleccion_final, schema=schema)
        print("✅ Colección final válida según el schema oficial de Postman v2.1.")
    except requests.exceptions.RequestException as e:
        print(f"⚠️ No se pudo descargar el schema de Postman para validación: {e}")
        print("   La colección se guardará sin validación oficial.")
    except ValidationError as e:
        print(f"❌ La colección final NO es válida según el schema de Postman: {e.message}")
    except Exception as e:
        print(f"❌ Ocurrió un error inesperado durante la validación: {e}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(coleccion_final, f, indent=2, ensure_ascii=False)

    print(f"\n🎉 Colección Postman generada en: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()