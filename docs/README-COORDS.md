# Busqueda por Coordenadas — Guia de Uso

Guia para usar el modo de busqueda por coordenadas geograficas (`--lat`, `--lng`, `--radius`) en lugar de nombre de ciudad.

---

## Cuando usar coordenadas vs texto

| Situacion                                                        | Modo recomendado                                        |
| ---------------------------------------------------------------- | ------------------------------------------------------- |
| Quieres una ciudad o pais completo                               | `--location "Madrid"`                                   |
| Quieres un barrio o zona especifica                              | `--lat` / `--lng` / `--radius`                          |
| La ciudad es ambigua (mismo nombre en varios paises)             | `--lat` / `--lng` — elimina ambiguedad                  |
| Prospectar alrededor de un punto concreto (clinica, hotel, mall) | `--lat` / `--lng` / `--radius`                          |
| Radio de menos de 2 km                                           | `--lat` / `--lng` — `--location` no tiene esa precision |

---

## Sintaxis

```bash
python main.py \
  --keyword "TERMINO DE BUSQUEDA" \
  --lat LATITUD \
  --lng LONGITUD \
  --radius KM \
  --max N
```

`--radius` es opcional (default: `1.0` km, minimo: `0.5` km).

Cuando se usan `--lat` y `--lng`, el parametro `--location` se ignora aunque lo pases.

---

## Como obtener las coordenadas

### Opcion A — Google Maps (web)

1. Abre Google Maps y navega al punto que quieres usar como centro.
2. Haz clic derecho sobre el mapa.
3. El primer elemento del menu contextual muestra las coordenadas: `-12.0907, -77.0428`.
4. Copia ese par: el primer numero es `--lat`, el segundo es `--lng`.

### Opcion B — Google Maps (desde la URL)

Cuando te desplazas por el mapa, la URL cambia a algo como:

```
https://www.google.com/maps/@-12.0907,-77.0428,15z
```

El formato es `@LAT,LNG,ZOOMz`. Usa LAT y LNG directamente.

### Opcion C — Google Maps (buscar un lugar)

1. Busca el lugar (ej: "Plaza de Armas Lima").
2. Haz clic en el resultado para abrir el panel lateral.
3. Haz clic derecho en el pin del mapa → "Que hay aqui?" → muestra coordenadas al pie de pantalla.

---

## Elegir el radio correcto

| Radio  | Equivale aproximadamente a | Casos de uso tipicos                         |
| ------ | -------------------------- | -------------------------------------------- |
| `0.5`  | 2-3 manzanas               | Un bloque comercial, una galeria, un mercado |
| `1.0`  | Un barrio pequeño          | Zona residencial, distrito medico            |
| `2.0`  | Varios barrios             | Distrito completo de una ciudad              |
| `5.0`  | Una zona amplia de ciudad  | Centro historico + alrededores               |
| `10.0` | Ciudad mediana completa    | Equivale casi a buscar por nombre de ciudad  |

Radios mayores a 10 km suelen dar los mismos resultados que `--location "NombreCiudad"`.

---

## Ejemplos practicos

### Dentistas en un radio de 1 km alrededor de un punto en Rimac, Lima

```bash
python main.py \
  --keyword "Dentistas" \
  --lat -12.0299 \
  --lng -77.0261 \
  --radius 1.0 \
  --max 20
```

### Farmacias en 500 metros alrededor de la Plaza Mayor de Madrid

```bash
python main.py \
  --keyword "Farmacias" \
  --lat 40.4153 \
  --lng -3.7074 \
  --radius 0.5 \
  --max 15
```

### Restaurantes en 2 km alrededor del centro de Miraflores, Lima

```bash
python main.py \
  --keyword "Restaurantes" \
  --lat -12.1186 \
  --lng -77.0312 \
  --radius 2.0 \
  --max 50 \
  --no-crawl \
  --no-enrich \
  --no-premium
```

El modo `--no-crawl --no-enrich --no-premium` es ideal para restaurantes: extrae nombre, direccion, telefono y calificacion sin coste de IA.

### Abogados en zona financiera de Santiago de Chile, sin modulos premium

```bash
python main.py \
  --keyword "Abogados" \
  --lat -33.4372 \
  --lng -70.6506 \
  --radius 1.5 \
  --max 40 \
  --no-premium
```

### Prospectar varias zonas del mismo barrio en paralelo

Apify no tiene problema con varios runs simultaneos. Lanza cada zona en una terminal diferente:

```bash
# Terminal 1 — zona norte del Rimac
python main.py -k "Clinicas" --lat -12.0250 --lng -77.0261 --radius 1.0 --max 30 --no-sheets

# Terminal 2 — zona sur del Rimac
python main.py -k "Clinicas" --lat -12.0350 --lng -77.0261 --radius 1.0 --max 30 --no-sheets

# Terminal 3 — zona este del Rimac
python main.py -k "Clinicas" --lat -12.0299 --lng -77.0200 --radius 1.0 --max 30 --no-sheets
```

Combina los CSV resultantes en Excel con Power Query o con un script.

---

## Combinar con otros flags

El modo coordenadas es compatible con todos los flags existentes:

```bash
# Con verbose para ver que pasa internamente
python main.py -k "Dentistas" --lat -12.0299 --lng -77.0261 --radius 1.0 -m 10 --verbose

# Sin modulos premium (mas rapido y economico)
python main.py -k "Fontaneros" --lat 40.4153 --lng -3.7074 --radius 2.0 -m 50 --no-premium

# Exportar a carpeta custom
python main.py -k "Hoteles" --lat -12.1186 --lng -77.0312 --radius 3.0 -m 100 \
  --output "output/hoteles_miraflores"

# Solo datos de Maps, sin coste de IA
python main.py -k "Peluquerias" --lat -12.0464 --lng -77.0428 --radius 1.0 -m 200 \
  --no-crawl --no-enrich --no-premium --no-sheets
```

---

## Reanudar un run interrumpido (modo coordenadas)

Si el run se detiene por limite de costo, el mensaje de checkpoint ya incluye las coordenadas:

```
[Checkpoint] Para reanudar: python main.py --resume 20260219_1430_dentistas \
  -k "Dentistas" --lat -12.0299 --lng -77.0261 --radius 1.0
```

Copia y ejecuta ese comando exacto.

---

## Lo que aparece en el banner al ejecutar

Con coordenadas el banner muestra:

```
========================================
  LocalNexus Intelligence Pipeline
========================================
  run_id:   20260219_1430_dentistas
  keyword:  Dentistas
  location: coords (-12.0299, -77.0261)  radio=1.0km
  max:      20
  fases:    crawl=True enrich=True premium=True
  export:   local=SI sheets=False
========================================
```

---

## Errores comunes

| Mensaje                                                | Causa                          | Solucion                                      |
| ------------------------------------------------------ | ------------------------------ | --------------------------------------------- |
| `--lat y --lng deben usarse juntos`                    | Pasaste uno sin el otro        | Incluye siempre ambos                         |
| `--radius minimo es 0.5 km`                            | Radio menor a 0.5              | Usa `--radius 0.5` como minimo                |
| `Debes proporcionar --location O el par --lat + --lng` | No se paso ninguna ubicacion   | Agrega `--location` o `--lat --lng`           |
| Sin resultados de Apify                                | Radio muy pequeño para la zona | Aumenta `--radius` o verifica las coordenadas |
