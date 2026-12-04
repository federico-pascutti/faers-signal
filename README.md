> [!CAUTION]
> **La desproporcionalidad NO es causalidad.** Un PRR alto significa que el
> evento se reportó más veces de lo esperado, no que la droga lo cause. FAERS
> tiene sesgo de reporte, sesgo de notoriedad, duplicados, y no tiene
> denominador de exposición.

# faers-signal

Detector de señales de desproporcionalidad sobre **FAERS** (FDA Adverse Event
Reporting System), consultado a través de la API pública de
[openFDA](https://open.fda.gov/apis/drug/event/).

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

La droga puede ser un nombre genérico (`ibuprofen`), varios separados por coma
(`ibuprofen,naproxen`) o una clase predefinida (`nsaids`, `tnf_inhibitors`;
ver [`groups.py`](src/faers_signal/groups.py)). El evento es un *Preferred Term*
de MedDRA, en inglés (`MELAENA`, `GASTRIC ULCER`).

## Instalación

Requiere Python 3.12 o posterior.

```bash
git clone <url-del-repo>
cd faers-signal
pip install .            # solo el paquete
pip install ".[dev]"     # con pytest, para correr los tests
```

Opcional: con una API key de openFDA (gratuita) el límite diario de consultas
es mayor. Se toma de la variable de entorno `OPENFDA_API_KEY` y nunca se
guarda en la caché.

## Uso

```bash
# Un par, o varios eventos para la misma droga
faers-signal --drug nsaids --event MELAENA --event "GASTRIC ULCER"

# Los 10 eventos más reportados con infliximab
faers-signal --drug infliximab --top 10
```

Salida en pantalla (extracto, datos de openFDA del 2026-12-04):

```
## nsaids — MELAENA

|               | evento | otro evento |
|---------------|-------:|------------:|
| **droga**     | a = 3,009 | b = 772,826 |
| **otra droga**| c = 19,022 | d = 20,259,302 |

N = 21,054,159 · esperado(a) = 811.8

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
`--offline` (solo caché, sin red) y `--refresh` (ignorar la caché).

## Tests

```bash
pytest                      # sin red: usa las fixtures de tests/fixtures/openfda/
pytest --refresh-fixtures   # vuelve a consultar la API real y sobrescribe las fixtures
```

Los tests cubren siete tipos de verificación: recuperación de señales
conocidas de la literatura, verificación cruzada (PRR en aritmética racional
exacta; simetría recíproca del ROR), validación de entrada, especificidad,
comparación del shrinkage del IC, valores de referencia calculados a mano para
χ², y escritura de las salidas. La CI de GitHub Actions instala el paquete
desde cero y corre `pytest` en cada push y pull request.

Uno de los tests de recuperación de verdad conocida **falla a propósito**: ver
[NOTAS.md](NOTAS.md).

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

Además de lo del recuadro: se cuentan reportes, no pacientes, y openFDA no
deduplica casos; una droga cuenta si aparece en el reporte en cualquier rol
(sospechosa o concomitante); solo se reconocen las drogas que openFDA pudo
normalizar a un nombre genérico; y los resultados cambian con cada
actualización trimestral de FAERS. Ver [NOTAS.md](NOTAS.md) para el detalle de
cada decisión.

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
