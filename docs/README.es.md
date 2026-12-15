> [!CAUTION]
> **La desproporcionalidad NO es causalidad.** Un PRR alto significa que el
> evento se reportó más veces de lo esperado, no que la droga lo cause. FAERS
> tiene sesgo de reporte, sesgo de notoriedad, duplicados, y no tiene
> denominador de exposición.

# faers-signal

Detector de señales de desproporcionalidad sobre **FAERS** (FDA Adverse Event
Reporting System). Tiene dos fuentes de datos: la API pública de
[openFDA](https://open.fda.gov/apis/drug/event/) y los **archivos trimestrales
ASCII** de la FDA, que son los que usa la mayoría de los estudios publicados
(ver [Archivos trimestrales de FAERS](#archivos-trimestrales-de-faers-ascii)).

**La tesis del proyecto:** el PRR de un mismo par droga-evento cambia mucho
según tres decisiones del analista: el rol de la droga, la composición de la
clase y el agrupamiento de términos del evento. Este repo mide cuánto.

## Sensibilidad del análisis

Todas las cifras son de la foto de openFDA del **2026-12-04** (las fixtures de
`tests/fixtures/openfda/`). Si se regeneran, cambian.

### 1. Rol de la droga: ¿cuenta como sospechosa o en cualquier rol?

En FAERS cada droga de un reporte tiene un rol: sospechosa, concomitante o
interactuante. Contar también las concomitantes agrega a la fila de la droga
reportes donde nadie la señaló como responsable.

**Los cuatro pares conocidos, con conteo exacto** (numerador y denominador;
se recorrieron 1.604.337 reportes anti-TNF y 775.835 de AINEs):

| Clase + evento | PRR, cualquier rol (IC95) | PRR, solo sospechosa (IC95) | Cociente |
|---|---|---|---:|
| anti-TNF + tuberculosis | 8,10 (7,82–8,39) | 8,18 (7,89–8,47) | 1,01 |
| AINEs + hemorragia GI   | 2,38 (2,32–2,44) | 3,78 (3,67–3,89) | 1,59 |
| AINEs + úlcera gástrica | 6,33 (6,11–6,56) | 10,73 (10,32–11,16) | 1,70 |
| AINEs + melena          | 4,13 (3,98–4,30) | 7,43 (7,12–7,75) | 1,80 |

| Clase | Reportes | Con la droga sospechosa |
|---|--:|--:|
| anti-TNF | 1 604 337 | 1 558 792 (97,2 %) |
| AINEs    | 775 835   | 344 426 (44,4 %) |

El rol importa según cómo se use la droga. Los anti-TNF casi siempre se
reportan como sospechosos, y el PRR cambia un 1 %. Los AINEs aparecen en más
de la mitad de sus reportes como medicación concomitante: al contarlos, el
denominador `a+b` crece mucho más que los casos, y la señal se diluye. Contando
solo como sospechosa, el PRR de los AINEs sube entre 1,6 y 1,8 veces, y los
IC95 de los dos modos no se superponen.

En drogas individuales el efecto puede ser mayor:

| Droga + evento | PRR, cualquier rol (IC95) | PRR, solo sospechosa (IC95) | Cociente |
|---|---|---|---:|
| ketoprofeno + hemorragia GI   | 2,34 (1,97–2,79) | 2,63 (2,04–3,39)   | 1,12 |
| ketoprofeno + úlcera gástrica | 7,61 (6,21–9,34) | 11,40 (8,82–14,73) | 1,50 |
| ketoprofeno + melena          | 8,15 (6,79–9,79) | 12,23 (9,71–15,39) | 1,50 |
| piroxicam + hemorragia GI     | 2,83 (2,25–3,56) | 6,39 (4,75–8,58)   | 2,26 |
| piroxicam + úlcera gástrica   | 6,06 (4,35–8,43) | 14,38 (9,49–21,78) | 2,37 |
| piroxicam + melena            | 3,29 (2,16–4,99) | 10,16 (6,41–16,08) | 3,09 |

Solo el 42 % de los reportes de ketoprofeno y el 26 % de los de piroxicam los
tienen como sospechosos.

El **default sigue siendo `--drug-role any`**: no necesita API key y corre en
segundos. `--drug-role suspect` es exacto, pero recorre todos los reportes de
la droga: unos minutos para una droga chica, alrededor de una hora para la
clase anti-TNF.

**Ojo:** openFDA no permite pedir "solo sospechosa" con una consulta: la
consulta obvia falla en silencio. Ver la sección
[El filtro de rol de openFDA falla en silencio](#el-filtro-de-rol-de-openfda-falla-en-silencio).

### 2. Composición de la clase: ¿la señal es de la clase o de un miembro?

`faers-signal class-sensitivity` calcula el PRR de la clase completa y el de
cada droga por separado. El cociente máx/mín se informa de dos maneras: solo
con los miembros que tienen **al menos 30 casos** (el número principal) y con
todos. Un miembro con 6 casos tiene un PRR con un IC95 enorme; si es él quien
pone el mínimo, el cociente mide ruido y no composición.

| Clase + evento | PRR clase | Rango con ≥ 30 casos | máx/mín (≥ 30) | máx/mín (todos) | Bajo el piso (casos) |
|---|---|---|---:|---:|---|
| anti-TNF + TUBERCULOSIS | 8,10 | 3,08 (etanercept) – 16,04 (infliximab) | **5,2** | 5,2 | — |
| AINEs + GASTROINTESTINAL HAEMORRHAGE | 2,38 | 1,96 (meloxicam) – 3,85 (indomethacin) | **2,0** | 4,1 | nabumetone (24), sulindac (27) |
| AINEs + GASTRIC ULCER | 6,33 | 4,02 (meloxicam) – 7,61 (ketoprofen) | **1,9** | 7,4 | nabumetone (6), sulindac (6), ketorolac (21) |
| AINEs + MELAENA | 4,13 | 1,49 (meloxicam) – 8,15 (ketoprofen) | **5,5** | 7,8 | nabumetone (7), sulindac (6), ketorolac (17), piroxicam (22), etodolac (23) |

El PRR de la clase anti-TNF (8,10) no describe a ninguno de sus miembros:
infliximab duplica ese valor, y etanercept y adalimumab (los de más reportes)
quedan en menos de la mitad. Los IC95 de infliximab y etanercept no se tocan.
Ahí el piso no cambia nada: los cinco anti-TNF tienen cientos de casos.

En los AINEs el piso cambia la lectura. Sin él, el mínimo lo pone nabumetona
(6 a 24 casos, IC95 que incluye 1) y los cocientes llegan a 7,8. Con él, la
hemorragia GI y la úlcera gástrica resultan bastante homogéneas en la clase
(cociente ~2), y solo la melena sigue dispersa (ketoprofeno frente a
meloxicam). **El piso de 30 es una elección de este proyecto, sin respaldo
bibliográfico**, y el número depende de él: con un piso de 100, el cociente de
melena baja a 4,6 y el de úlcera gástrica a 1,6. Se cambia con `--min-cases`.

### 3. Agrupamiento de términos: ¿un Preferred Term o un grupo?

| Clase + evento | PT único: a | PRR (IC95) | Grupo: a | PRR (IC95) | Cociente |
|---|--:|---|--:|---|---:|
| anti-TNF + tuberculosis | 5 149 | 8,10 (7,82–8,39) | 9 576 (`tuberculosis_all`, 15 PT) | 8,23 (8,02–8,45) | 1,02 |
| AINEs + hemorragia GI   | 6 975 | 2,38 (2,32–2,44) | 20 513 (`gi_haemorrhage`, 13 PT) | 2,74 (2,71–2,78) | 1,15 |
| AINEs + úlcera gástrica | 3 709 | 6,33 (6,11–6,56) | 5 158 (`gastric_ulcer`, 5 PT) | 6,62 (6,42–6,82) | 1,05 |

Agrupar casi duplica los casos de tuberculosis, pero el PRR cambia un 2 %. Es
el eje que menos mueve el PRR: sobre todo gana precisión.

**En resumen:** sobre estos datos, la composición de la clase (hasta ×5,5
entre miembros con al menos 30 casos) y el rol de la droga (×1,6–1,8 en la
clase AINEs, hasta ×3,1 en una droga individual, pero solo ×1,01 en anti-TNF)
mueven el PRR mucho más que el agrupamiento de términos (hasta ×1,15).

## El filtro de rol de openFDA falla en silencio

Es el hallazgo más importante de este repo. Para contar una droga solo cuando
fue reportada como **sospechosa**, la consulta natural en openFDA es:

```
patient.drug.openfda.generic_name:"piroxicam" AND patient.drug.drugcharacterization:1
```

`drugcharacterization` es el rol de cada droga del reporte: 1 sospechosa,
2 concomitante, 3 interactuante. La consulta se lee como "reportes donde el
piroxicam es sospechoso", pero **no es lo que hace**. Devuelve los reportes
donde aparece piroxicam **y alguna droga, cualquiera, es sospechosa**. Como
casi todo reporte tiene alguna droga sospechosa, el "filtro" no filtra:

| Droga | Reportes | Con la consulta "sospechosa" | Sospechosa de verdad (conteo exacto) |
|---|--:|--:|--:|
| levothyroxine | 304 536 | 304 048 (99,8 %) | — |
| omeprazole | 453 751 | 452 194 (99,7 %) | — |
| infliximab | 247 395 | 247 321 (99,97 %) | — |
| ketoprofen | 13 429 | 13 328 (99,2 %) | 5 645 (42,0 %) |
| piroxicam | 6 402 | 6 369 (99,5 %) | 1 695 (26,5 %) |

La levotiroxina es el ejemplo fácil de recordar: es una medicación crónica,
y la consulta dice que fue sospechosa en el 99,8 % de sus reportes. Su conteo
exacto no está medido acá; ketoprofeno y piroxicam, que sí lo están, muestran
la magnitud del error.

**Por qué es silencioso.** La consulta es válida, openFDA responde
`200 OK` y el número es plausible: no hay error ni advertencia. El problema
está en cómo se indexa `patient.drug`. Es un arreglo con un objeto por droga,
pero el índice no conserva qué rol corresponde a qué droga dentro de cada
reporte: guarda la lista de todos los nombres y la lista de todos los roles
por separado. Por eso `generic_name:"x" AND drugcharacterization:1` se
cumple si "x" está en la primera lista y "1" en la segunda, aunque
correspondan a drogas distintas. (openFDA está construida sobre
Elasticsearch, y esto coincide con cómo Elasticsearch indexa por defecto los
arreglos de objetos que no se declaran `nested`.)

**Cuánto importa.** Para piroxicam + melena:

| Cómo se cuenta | PRR (IC95) |
|---|---|
| cualquier rol | 3,29 (2,16–4,99) |
| consulta "sospechosa" de openFDA | 3,30 (2,18–5,01) |
| sospechosa, conteo exacto | **10,16** (6,41–16,08) |

Quien use esa consulta cree haber restringido a sospechosas y obtiene el
mismo número que sin restringir. Pasa por alto una diferencia de tres veces,
y nada se lo avisa.

**Cómo lo resuelve este repo.** `--drug-role suspect` no usa esa consulta.
Recorre los reportes y, para cada uno, busca la entrada de *nuestra* droga y
mira *su* rol (`classify_report` en
[`openfda.py`](../src/faers_signal/openfda.py)). Es exacto, pero hay que
recorrer todos los reportes de la droga (~29 KB cada uno): para la clase
anti-TNF son 1,6 millones, alrededor de una hora con API key. Los tests de
[`tests/test_drugcharacterization.py`](../tests/test_drugcharacterization.py)
fijan este comportamiento. Si openFDA cambiara la indexación, fallarían, y
habría que ir a mirar.

> [!WARNING]
> **La búsqueda por nombre genérico de openFDA también puede perder casos.**
> Este repo busca la droga en `patient.drug.openfda.generic_name`, un campo
> que solo existe si openFDA pudo armonizar el producto contra el SPL de
> EE. UU.
>
> Ejemplo medido: infliximab + tuberculosis en 2019, en cualquier rol, por
> la **fecha de la versión más reciente** de cada caso (`receiptdate` en
> openFDA, `fda_dt` en los archivos trimestrales). openFDA cuenta **76**
> casos; los archivos trimestrales de la FDA, **150**. Los 150 se buscaron
> uno por uno en openFDA:
>
> - **75** coinciden con la búsqueda por `generic_name`;
> - **42** tienen la tuberculosis, un `receiptdate` de 2019 e infliximab
>   como principio activo (`activesubstancename`), pero ningún
>   `generic_name`. El producto está informado con un nombre que no figura
>   en el SPL de EE. UU. (`INFLIXIMAB, RECOMBINANT`, `REVELLEX`, `REMSIMA`,
>   `BIO-MANGUINHOS INFLIXIMABE`);
> - **33** se actualizaron después de 2019 (`receiptdate` de 2020 a 2024).
>   openFDA solo guarda la última versión de cada caso, así que quedan
>   fuera del año. Por eso no cuentan, tengan o no `generic_name`.
>
> El caso 76 de openFDA está en una lista de casos eliminados de 2019; por
> eso los archivos trimestrales no lo cuentan.
>
> Si se compara lo mismo de los dos lados, las fuentes coinciden: principio
> activo y **fecha de la primera versión** (`receivedate` en openFDA,
> `init_fda_dt` en los archivos trimestrales) dan **137** casos en openFDA
> y **135** en los archivos trimestrales. Ver
> [Comparación con openFDA](#comparación-con-openfda).
>
> Las cifras de openFDA de este README no se recalcularon: pueden subcontar
> los productos que openFDA no armoniza. Detalle en NOTAS.md.

## Qué hace

Dado un par droga-evento (o una droga y sus N eventos más reportados):

1. Consulta openFDA y arma la tabla 2x2 de reportes:

   |                | evento | otro evento |
   |----------------|:------:|:-----------:|
   | **droga**      |   a    |      b      |
   | **otra droga** |   c    |      d      |

2. Calcula cuatro estadísticas, cada una con su intervalo del 95 %:
   PRR, ROR, chi-cuadrado (con su valor p) e IC (Information Component).
3. Evalúa por separado tres criterios de señal:

   | Criterio | Condición |
   |---|---|
   | Evans | PRR ≥ 2 **y** χ² ≥ 4 **y** a ≥ 3 |
   | ROR   | a ≥ 3 **y** límite inferior del IC95 del ROR > 1 |
   | IC    | IC025 > 0 |

4. Escribe un **CSV** (una fila por par) y un **reporte Markdown** legible.

5. Mide la sensibilidad del PRR a la composición de una clase
   (`class-sensitivity`).

La droga puede ser un nombre genérico (`ibuprofen`), varios separados por coma
(`ibuprofen,naproxen`) o una clase predefinida (`nsaids`, `tnf_inhibitors`;
ver [`groups.py`](../src/faers_signal/groups.py)). El evento es un *Preferred Term*
de MedDRA en inglés (`MELAENA`, `GASTRIC ULCER`) o el nombre de un grupo de
términos.

### Grupos de términos de evento

Los grupos están en
[`src/faers_signal/data/event_groups.toml`](../src/faers_signal/data/event_groups.toml):
`tuberculosis_all` (15 PT), `gi_haemorrhage` (13 PT) y `gastric_ulcer` (5 PT).
**Son listas de este proyecto, no SMQ de MedDRA** (las SMQ son licenciadas).
Cada una dice explícitamente qué términos incluye y cuáles se excluyeron a
propósito y por qué (por ejemplo, los tests de tamizaje de tuberculosis o
`RECTAL HAEMORRHAGE`). Para agregar un grupo alcanza con editar el TOML.

### Términos no clínicos

`--top N` devuelve por defecto los N eventos **clínicos** más reportados. Los
términos que no describen un evento adverso se excluyen del ranking. Son 22,
listados explícitamente en
[`src/faers_signal/nonclinical.py`](../src/faers_signal/nonclinical.py), en
cuatro categorías:

- **uso del producto:** `OFF LABEL USE`, `PRODUCT USE ISSUE`,
  `INCORRECT DOSE ADMINISTERED`, …
- **falta de eficacia:** `DRUG INEFFECTIVE`, `TREATMENT FAILURE`, …
- **calidad del producto o dispositivo:** `PRODUCT QUALITY ISSUE`,
  `DEVICE ISSUE`
- **exposición sin evento:** `NO ADVERSE EVENT`, `EXPOSURE DURING PREGNANCY`, …

Nunca se descartan en silencio. Se listan en el reporte y en stderr, y el
ranking completo se guarda en `<salida>_ranking.csv` con las columnas
`non_clinical` e `included`. Con `--include-non-clinical` se analizan y
quedan marcados.

## Instalación

Requiere Python 3.12 o posterior.

```bash
git clone <url-del-repo>
cd faers-signal
pip install .            # solo el paquete
pip install ".[dev]"     # con pytest, para correr los tests
```

**API key de openFDA:** no hace falta para el modo por defecto, pero sí para
`--drug-role suspect`, que recorre reportes. Es gratuita: se pide en
<https://open.fda.gov/apis/authentication/> con un email. Se lee **solo** de
la variable de entorno:

```bash
export OPENFDA_API_KEY=...   # en la terminal; nunca en un archivo del repo
```

No se escribe en la caché, en los puntos de control ni en los mensajes de
error. Archivos como `.env` o `*.key` están en `.gitignore` por si acaso.

## Uso

```bash
# Un par, o varios eventos (PT o grupo) para la misma droga
faers-signal pairs --drug nsaids --event MELAENA --event gastric_ulcer

# Los 10 eventos clínicos más reportados con infliximab
faers-signal pairs --drug infliximab --top 10

# PRR de la clase completa vs. cada droga por separado
# (--min-cases: piso de casos para el cociente principal, default 30)
faers-signal class-sensitivity --drug tnf_inhibitors --event TUBERCULOSIS

# Contar la droga solo como sospechosa (exige OPENFDA_API_KEY; recorre los
# reportes de la droga: segundos para piroxicam, ~1 h para la clase anti-TNF)
faers-signal pairs --drug piroxicam --event MELAENA --drug-role suspect
```

Sin subcomando se asume `pairs`.

Salida en pantalla (extracto, datos de openFDA del 2026-12-04):

```
## nsaids — MELAENA

|               | evento | otro evento |
|---------------|-------:|------------:|
| **droga**     | a = 3,009 | b = 772,826 |
| **otra droga**| c = 19,022 | d = 20,259,302 |

N = 21,054,159 · esperado(a) = 811.8 · rol de la droga: any

| Estadística | Valor (IC 95 %) |
|---|---|
| PRR | 4.13 (3.98–4.30) |
| ROR | 4.15 (3.99–4.31) |
| χ² (Yates) | 6177.66 (p < 1e-300) |
| IC | 1.89 (1.84–1.94) |

| Criterio | ¿Señal? |
|---|---|
| Evans (PRR ≥ 2, χ² ≥ 4, a ≥ 3) | **sí** |
| ROR (a ≥ 3, IC95 inferior > 1) | **sí** |
| IC (IC025 > 0) | **sí** |
```

Y escribe `salida/faers_nsaids.csv` y `salida/faers_nsaids.md`.

Opciones útiles: `--out-dir` (carpeta de salida), `--cache-dir` (dónde se
guardan las respuestas de la API; por defecto `~/.cache/faers-signal`),
`--offline` (solo caché, sin red), `--refresh` (ignorar la caché),
`--drug-role {any,suspect}` y `--max-download` (tope de reportes a recorrer
en modo `suspect`, por defecto 2 000 000).

En modo `suspect` el progreso sale por stderr (reportes recorridos, ritmo y
tiempo restante). Se respetan los 240 pedidos por minuto de openFDA, con
reintentos ante errores 429, 5xx y de red. Si la corrida se corta, los conteos
hechos quedan en un punto de control y **repetir el mismo comando la retoma**.
Los reportes nunca se guardan: se cuenta el rol en cada página y la página se
descarta.

## Tests

```bash
pytest                      # sin red: usa las fixtures de tests/fixtures/openfda/
pytest --refresh-fixtures   # vuelve a consultar la API real y sobrescribe las fixtures
pytest -m slow --run-slow   # tests lentos con red y datos reales (fuera de CI)
```

Los tests de los archivos trimestrales corren contra zips **sintéticos**
generados en cada sesión ([`tests/quarterly_fixtures.py`](../tests/quarterly_fixtures.py)):
nunca se bajan datos reales en CI. Esos zips imitan las mañas de los
archivos reales y cubren:

- columnas con nombres variables;
- un caso con tres versiones en trimestres distintos;
- casos eliminados;
- la transición LAERS/FAERS;
- el filtro por rol;
- un test de especificidad: cambiar el rol solo mueve casos entre la fila
  de la droga y la de otra droga, y deja iguales N, `a+c` y el flujo.

**Las fixtures son una foto de openFDA del 2026-12-04.** FAERS se actualiza
cada trimestre. Si se regeneran, los números cambian, y algunos tests de
regresión (por ejemplo, el PRR exacto de los tres anti-TNF clásicos) van a
fallar a propósito para avisar que los datos se movieron. Un refresh completo
exige `OPENFDA_API_KEY` y tarda alrededor de **dos horas**, por las
recorridas de rol de las clases anti-TNF y AINEs. Los tests normales corren
sin red y sin key: la key real nunca llega a un test.

Los tests cubren siete tipos de verificación: recuperación de señales
conocidas, verificación cruzada (PRR en aritmética racional exacta; simetría
recíproca del ROR), validación de entrada, especificidad, comparación del
shrinkage del IC, valores de referencia calculados a mano para χ², y escritura
de las salidas. A eso se suman tests de los tres ejes de sensibilidad. La CI
de GitHub Actions instala el paquete desde cero y corre `pytest` en cada push
y pull request.

**Sobre las tolerancias de "verdad conocida":** los valores de referencia de
los AINEs (PRR ~2,5; ~6,3; ~4,2) no tienen una fuente bibliográfica
verificada, y **la tolerancia de ±20 % es una elección de este proyecto, sin
respaldo bibliográfico**. Para anti-TNF + tuberculosis, en lugar de un rango de
literatura, los tests afirman lo que mide este pipeline con una definición
explícita, y que el PRR de infliximab supera más de 3 veces al de etanercept.
Los valores de referencia de los AINEs coinciden con el conteo en **cualquier
rol**. Contando solo como sospechosa (3,78; 10,73; 7,43) quedarían los tres
fuera del ±20 %. Por eso esos tests fijan `drug_role="any"` explícitamente.

## Archivos trimestrales de FAERS (ASCII)

La FDA publica FAERS cada trimestre como archivos ASCII delimitados por `$`
(*FAERS Quarterly Data Extract*). Este repo los baja, los normaliza y calcula
la tabla 2x2 con todas las decisiones del analista declaradas en un archivo
de configuración. El objetivo es poder reproducir estudios publicados, que
casi siempre parten de estos archivos y no de openFDA.

```bash
export FAERS_DATA_DIR=~/datos/faers        # FUERA del repo (default ~/.local/share/faers-signal/quarterly)
faers-signal quarterly-download --from 2014Q3 --to 2023Q4   # idempotente
faers-signal quarterly-ingest   --from 2014Q3 --to 2023Q4   # zip -> Parquet
faers-signal quarterly-verify                               # tamaños y sha256 del manifiesto
faers-signal quarterly-study --config estudio.toml          # tabla 2x2 + métricas + registro
faers-signal quarterly-study --replay salida/estudio.run.json
```

Son varios GB. El directorio de datos no puede estar dentro del repo (el
comando lo rechaza), y los zip y Parquet están igual en `.gitignore`.

### Descarga e ingesta

- **Descarga.** Los links salen de la
  [página oficial](https://fis.fda.gov/extensions/FPD-QDE-FAERS/FPD-QDE-FAERS.html),
  porque la mayúscula de la Q cambia entre trimestres
  (`faers_ascii_2026q3.zip`, `faers_ascii_2024Q4.zip`, `aers_ascii_2004q1.zip`).
  `manifest.json` guarda por zip el trimestre, la URL, el tamaño y el
  sha256. Un zip que ya está y coincide con el manifiesto no se vuelve a
  bajar.
- **Ingesta.** Cada tabla (DEMO, DRUG, REAC obligatorias; OUTC, RPSR, THER,
  INDI si están) pasa a Parquet con nombres de columna canónicos. Las
  diferencias entre trimestres que se normalizan:
  - LAERS (hasta 2012Q3) usa `ISR`/`CASE`; FAERS, `PRIMARYID`/`CASEID`/`CASEVERSION`;
  - las mayúsculas cambian entre trimestres;
  - `GNDR_COD` pasó a llamarse `SEX`;
  - 2012Q4 trae `outc_code`, `lot_nbr`, ` rept_dt` con un espacio y un BOM;
  - `PROD_AI` existe desde 2014Q3.
- **Filas irregulares.** Ninguna se descarta en silencio. Las filas de
  LAERS terminan con un `$` de más, y hay campos de texto partidos en dos
  líneas: las dos cosas se reparan y se cuentan. Una fila que no cierra con
  el número de columnas se rechaza, se cuenta y se guarda como muestra en
  `ingest.json`. Lo mismo pasa con cualquier `.txt` del zip que no se
  reconozca.
- **Listas de casos eliminados.** Existen desde 2019Q1. Los nombres
  reales varían: `deleted/ADR19Q1DeletedCases.txt`,
  `deleted/AllDeletedCases.txt` (acumulativa, solo en 2019Q1) y
  `Deleted/DELETE26Q3.txt`. Se leen todas.

### Configuración del estudio

Plantilla comentada: [`ejemplos/estudio_trimestral.toml`](../ejemplos/estudio_trimestral.toml).

| Clave | Valores | Por defecto |
|---|---|---|
| `quarters` | `["2014Q3", "2023Q4"]`: los archivos que se cargan | obligatoria |
| `dedup_rule` | `none`, `fda`, `latest_primaryid` | `fda` |
| `deleted_cases` | `range_end`, `all_downloaded`, `ignore` | `range_end` (`ignore` con `none`) |
| `merge_laers_faers` | ¿el `CASE` de LAERS y el `CASEID` de FAERS son el mismo caso? | `false` |
| `date_field` | `quarter`, `fda_dt`, `init_fda_dt`, `event_dt` | `quarter` |
| `period` | `["2019-01-01", "2019-12-31"]`, solo con `fda_dt`/`init_fda_dt`/`event_dt` | los límites de `quarters` |
| `roles` | `PS`, `SS`, `C`, `I` (y `DN` desde 2024Q4) | obligatoria |
| `event_pts` | lista de Preferred Terms de MedDRA | obligatoria |
| `drug_names` | principios activos y/o marcas | obligatoria |
| `drug_match` | `exact`, `contains` (subcadena del nombre normalizado) | `exact` |
| `drug_fields` | `prod_ai_then_drugname`, `both` | `prod_ai_then_drugname` |
| `include_combinations` | ¿cuenta `NAPROXEN\ESOMEPRAZOLE` como naproxeno? | `true` |
| `comparator` | `"all"` o una lista de drogas activas | `"all"` |
| `comparator_roles` | roles del comparador | los mismos `roles` |
| `excluded_role_cases` | droga solo en un rol excluido: `comparator` (va a "otra droga") o `exclude` | `comparator` |
| `[filters]` | `country` (+ `country_field`), `reporter`, `sex`, `age_years` | sin filtros |

Lo que conviene saber de cada decisión:

- **Deduplicación `fda`.** Por cada `CASEID`, la versión con mayor
  `CASEVERSION`. Si empatan, la de mayor `FDA_DT`; después, la de mayor
  `PRIMARYID`; por último, la del trimestre más reciente, que cubre la misma
  versión publicada en dos extractos (FAQ 29 de la FDA). **LAERS no tiene
  `CASEVERSION`**: allí la regla queda en mayor `FDA_DT` y luego mayor
  `ISR`. Con `none`, la unidad de conteo es el reporte (cada versión de cada
  trimestre); con las otras reglas, el caso.
- **Eliminados `range_end`.** Se aplican las listas publicadas hasta el
  último trimestre del rango: las que tenía quien analizó ese período. Para
  un rango 2020Q1–2020Q4 hacen falta también las de 2019, y si no están
  bajadas el cálculo lo dice. Son `CASEID` de FAERS: no se aplican a casos
  de LAERS, salvo con `merge_laers_faers`.
- **LAERS y FAERS.** La documentación de la FDA no dice que un caso de
  LAERS conserve su número en FAERS: por eso `merge_laers_faers` es
  opcional y está apagado. Hay evidencia empírica a favor, pero no es
  documentación: 13.021 `CASE` de LAERS 2012Q3 reaparecen como `CASEID` en
  FAERS 2012Q4, con la misma edad, el mismo sexo y la misma fecha de evento
  en las muestras revisadas. Las numeraciones se superponen igual: 4.732
  ISR de 2012Q3 también coinciden con algún `CASEID` de 2012Q4. Detalle en
  NOTAS.md.
- **Droga.** Se compara el nombre normalizado (mayúsculas, espacios
  colapsados, sin punto final). Se usa `PROD_AI` cuando existe y `DRUGNAME`
  si no. **`PROD_AI` no existe antes de 2014Q3**, así que en esos
  trimestres todo depende de `DRUGNAME`. El resultado informa cuántos casos
  coincidieron por cada campo. Una marca casi nunca está en `PROD_AI`: si
  `drug_names` trae marcas, usá `drug_fields = "both"`.
- **Rol exacto.** Cuenta la fila de DRUG que coincide en nombre, con *su*
  `ROLE_COD`: es justo lo que openFDA no permite (ver
  [El filtro de rol de openFDA falla en silencio](#el-filtro-de-rol-de-openfda-falla-en-silencio)).
- **Qué fecha define el período.** Se lee siempre de la versión que eligió
  la deduplicación:
  - `fda_dt`: cuándo recibió la FDA esa versión. Equivale a `receiptdate`
    de openFDA cuando la versión elegida es la última que existe;
  - `init_fda_dt`: cuándo recibió la FDA la primera versión del caso.
    Equivale a `receivedate` de openFDA: en 150 casos de 2019 coincidieron
    al día. LAERS no la tiene y allí cuenta como fecha faltante;
    **Ojo:** la FDA puede publicar un caso en el extracto siguiente al de
    su recepción (FAQ 2). Si el último trimestre cargado es el último del
    período, el cálculo avisa y estima cuántos casos podrían faltar, con
    la proporción de casos publicados un trimestre tarde en los trimestres
    cargados. No carga el trimestre siguiente: para incluirlos, sumalo a
    `quarters`;
  - `event_dt`: fecha del evento adverso.
- **Fechas.** Con `date_field = "event_dt"`, `"fda_dt"` o `"init_fda_dt"`, las fechas
  parciales (`YYYYMM`, `YYYY`) se ubican en su primer día. Los casos sin
  fecha o con una fecha inválida se cuentan y se informan.
- **Filtros.** Un valor faltante en un campo filtrado excluye la unidad, y
  se informa cuántas fueron. Con `country`, dos cosas de LAERS:
  - no tiene `OCCR_COUNTRY`: con ese campo, todos sus casos cuentan como
    faltantes;
  - su `REPORTER_COUNTRY` trae nombres completos (`UNITED STATES`). Al
    calcular, se convierten a códigos ISO 3166-1 (`US`) con una tabla
    versionada en el repo,
    [`src/faers_signal/data/laers_countries.toml`](../src/faers_signal/data/laers_countries.toml).
    El Parquet no se toca y el valor original queda en
    `reporter_country_original`. Los nombres sin equivalencia (en 2012Q3,
    solo `European Union`) conservan el nombre y se informan en
    `details.laers_country_map.unmapped`. El sha256 de la tabla queda en el
    registro de cada cálculo.

### Trazabilidad

Cada cálculo escribe `<nombre>.csv`, `<nombre>.md` y `<nombre>.run.json`. El
registro guarda:

- la configuración resuelta, con todos los valores por defecto aplicados, y
  su sha256;
- por trimestre usado, el zip, su sha256 y la versión del lector, resumidos
  en un `data_sha256`;
- el commit de git;
- el flujo de unidades: cuántas entraron y cuántas salieron en cada paso,
  con el motivo (deduplicación, eliminados, período, cada filtro, rol
  excluido, sin comparador).

`--replay` vuelve a correr el cálculo. Falla si cambió un zip, la versión
del lector o los conteos.

### Comparación con openFDA

`tests/test_quarterly_vs_openfda.py` es un test lento y opcional, fuera de
CI (`pytest -m slow --run-slow`). Compara infliximab + tuberculosis en 2019:

- **Droga:** por principio activo de los dos lados (`activesubstancename`
  en openFDA, `drug_fields = "both"` en ASCII).
- **Período:** la fecha en que la FDA recibió la **primera** versión del
  caso: `receivedate` en openFDA, `init_fda_dt` en ASCII. Las dos fechas
  coincidieron al día en los 150 casos revisados a mano.
- **Tolerancia:** ±15 %, **elegida por este proyecto, sin respaldo
  bibliográfico**.

**Pasa:**

| | ASCII | openFDA | Diferencia |
|---|--:|--:|--:|
| a | 135 | 137 | −1,5 % |
| a+b | 15.724 | 16.617 | −5,4 % |

La diferencia en `a` está explicada caso por caso: 3 casos solo en openFDA
y 1 solo en ASCII (detalle en NOTAS.md). Viene de que openFDA mira la
versión de cada caso a hoy, y el ASCII de 2019, la de 2019.

Antes el test comparaba la fecha de la versión más reciente (`receiptdate`
contra `fda_dt`) y fallaba, 150 contra 118: 33 casos se habían actualizado
después de 2019.

## Las estadísticas, en lenguaje llano

Todas comparan **cuán seguido aparece el evento en los reportes de la droga**
contra **cuán seguido aparece en el resto de la base**. Ninguna mide riesgo:
FAERS no sabe cuántas personas tomaron la droga, solo cuántas veces alguien la
mencionó en un reporte.

**PRR (Proportional Reporting Ratio).**
`(a/(a+b)) / (c/(c+d))`. De todos los reportes de la droga, ¿qué fracción
menciona el evento? ¿Y en los reportes de las demás drogas? El PRR es el
cociente. PRR = 3 quiere decir que, entre los reportes de esta droga, el
evento aparece en una proporción tres veces mayor que en el resto. El
intervalo del 95 % se calcula sobre el logaritmo del PRR.

**ROR (Reporting Odds Ratio).**
`(a·d)/(b·c)`. La misma idea que el PRR, pero con *odds* (evento contra no
evento) en lugar de proporciones. Cuando el evento es raro, PRR y ROR dan casi
lo mismo. Tiene una propiedad útil: si se invierte la comparación, el ROR se
invierte exactamente (1/ROR). Su intervalo es el de Woolf, sobre el logaritmo.

**Chi-cuadrado (χ²).**
Mide cuánto se aparta la tabla observada de la que se esperaría si droga y
evento se reportaran de forma independiente. No mide el tamaño del efecto: con
millones de reportes, diferencias mínimas dan χ² enormes. Por eso el criterio
de Evans lo combina con el PRR y con un mínimo de 3 casos. Se usa la corrección
de Yates, como en la definición original del criterio. No tiene intervalo de
confianza (no estima un efecto); se informa su valor p.

**IC (Information Component).**
`log2(observado / esperado)`, donde *esperado* es cuántos reportes con droga y
evento habría si fueran independientes: `(a+b)(a+c)/N`. IC = 1 significa el
doble de lo esperado; IC = 0, lo esperado. La versión usada aplica
**shrinkage**: suma 0,5 al observado y al esperado, lo que "encoge" el IC hacia
0 cuando hay pocos reportes. Así, 2 casos donde se esperaba 0,5 (×4) dan un IC
menor que 200 casos donde se esperaban 50 (también ×4): lo primero puede ser
casualidad, lo segundo difícilmente. El criterio de señal usa **IC025**, el
límite inferior del intervalo de credibilidad del 95 %: hay señal si incluso
en el escenario pesimista el evento se reporta más de lo esperado.

## Limitaciones

Además de lo del recuadro: con openFDA se cuentan reportes, no pacientes, y
openFDA no deduplica casos (los archivos trimestrales sí, con la regla que se
declare); por defecto una droga cuenta en cualquier rol (ver
"Sensibilidad"); solo se reconocen las drogas que openFDA pudo normalizar a un
nombre genérico; la búsqueda por nombre incluye combinaciones (por ejemplo,
"naproxen" incluye naproxeno + esomeprazol); y los resultados cambian con
cada actualización trimestral de FAERS. Ver [DECISIONS.md](DECISIONS.md) para el detalle de
cada decisión.

## Trabajo futuro

Los archivos trimestrales ya están implementados (ver arriba). Pendientes:

- **Cruzar los ejes de sensibilidad con los archivos trimestrales.** El rol
  exacto ya es un filtro por fila; falta medir el eje de rol para cualquier
  droga y clase, y cruzarlo con los de clase y términos.
- **Capa de indicación.** La tabla `INDI` ya se ingiere. Falta usarla para
  tratar la confusión por indicación (por ejemplo, `CROHN^S DISEASE` en el
  top-N de infliximab).
- **Normalización de nombres de droga.** Hoy se compara texto normalizado
  de `PROD_AI`/`DRUGNAME`. Un diccionario (RxNorm) haría que las listas de
  nombres dependan menos del analista.
- Otros pendientes (detalle en [DECISIONS.md](DECISIONS.md)): el enmascaramiento
  como cuarto eje y una capa de plausibilidad mecanística por definir.

## Referencias

- Evans SJW, Waller PC, Davis S. Use of proportional reporting ratios (PRRs)
  for signal generation from spontaneous adverse drug reaction reports.
  *Pharmacoepidemiol Drug Saf.* 2001;10:483–486.
- Norén GN, Hopstadius J, Bate A. Shrinkage observed-to-expected ratios for
  robust and transparent large-scale pattern discovery. *Stat Methods Med
  Res.* 2013;22:57–69.
- Bate A, Lindquist M, Edwards IR, et al. A Bayesian neural network method for
  adverse drug reaction signal generation. *Eur J Clin Pharmacol.*
  1998;54:315–321.
