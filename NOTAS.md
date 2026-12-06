# NOTAS

## Discrepancia: anti-TNF + tuberculosis (test fallando a propósito)

`tests/test_known_truth.py::test_prr_en_rango_de_literatura[anti-TNF+tuberculosis]`

- Esperado (consigna): PRR entre 6,9 y 7,5.
- Obtenido: **PRR = 8,10 (IC95 7,82–8,39)**; a = 5149, b = 1 599 188,
  c = 7706, d = 19 442 116. Fixtures descargadas el 2026-12-04.
- Clase usada: infliximab, adalimumab, etanercept, certolizumab pegol,
  golimumab. Evento: PT MedDRA `TUBERCULOSIS` (solo ese término).
- El test NO se ajustó.

Sensibilidad explorada (para la discusión; nada de esto cambió el test):

| Definición                                   | a    | PRR (IC95)          |
|----------------------------------------------|------|---------------------|
| infliximab                                   | 2059 | 16,04 (15,30–16,81) |
| adalimumab                                   | 1567 | 3,90 (3,69–4,11)    |
| etanercept                                   | 1062 | 3,08 (2,90–3,28)    |
| certolizumab pegol                           | 427  | 6,03 (5,48–6,64)    |
| golimumab                                    | 495  | 9,70 (8,87–10,61)   |
| infliximab + adalimumab + etanercept         | 4328 | 6,83 (6,58–7,08)    |
| 5 anti-TNF, 5 PTs de TB (pulmonar, latente…) | 8684 | 8,25 (8,03–8,48)    |

El PRR de "la clase" depende mucho de qué drogas entran: con solo los tres
anti-TNF clásicos da 6,83, apenas debajo del rango. Ninguna definición
razonable que probé cae dentro de 6,9–7,5, así que sospecho que el rango
viene de otra versión de FAERS, otra definición de caso o de otra base.
**Pregunta: ¿de qué publicación salen los rangos?** Sin la fuente no puedo
alinear la definición de clase ni el período.

---

## ⚠️ Conflicto en la consigna: "pytest en verde" vs. "dejá el test fallando"

La definición de terminado pide pytest en verde, y la instrucción sobre
verdad conocida pide dejar fallando el test que no caiga en rango. Seguí la
instrucción específica: **pytest da 85 pasados y 1 fallado**
(`anti-TNF+tuberculosis`), y por lo tanto **la CI va a quedar en rojo** en
cuanto subas el repo. No lo marqué `xfail` porque eso sería, en la práctica,
hacer que pase. Cuando lo decidas, las salidas razonables son:
(a) cambiar el rango con una fuente que lo justifique, (b) cambiar la
definición de clase, o (c) marcarlo `xfail(strict=True)` con la explicación.

## Discrepancia con la consigna: el test de especificidad de `d`

La consigna pedía testear que "aumentar `d` no cambia el PRR pero sí el ROR".
**La primera mitad es falsa algebraicamente**: `d` aparece en el denominador
del PRR, `c/(c+d)`. Si `d` sube, `c/(c+d)` baja y el PRR **sube**.
Ejemplo: a=10, b=200, c=300, d=100 000 → d=110 000 sube el PRR un 9,97 %.

No escribí un test que afirme algo falso. Lo que testeé (en `test_ror.py` y
`test_prr.py`):

- aumentar `a` sube PRR y ROR;
- aumentar `d` un 10 % cambia el ROR exactamente un 10 % (ROR es lineal en d)
  y el PRR algo menos (0 < ΔPRR < ΔROR), porque con d ≫ c el cociente
  c/(c+d) apenas se mueve;
- multiplicar `c` y `d` por el mismo factor **no** cambia el PRR (lo que sí es
  invariante: el PRR depende de la proporción de la fila comparadora, no de su
  tamaño).

**Pregunta:** ¿qué propiedad tenías en mente? Si era "d casi no mueve el PRR
cuando d ≫ c", se puede testear con una tolerancia explícita.

---

## Decisiones tomadas

### Estadística

1. **Chi-cuadrado con corrección de Yates** por defecto: es la que usa el
   criterio de Evans (2001). La versión sin corrección está disponible
   (`yates=False`) y testeada. Si |ad − bc| < N/2 la corrección se trunca en
   0, igual que scipy.
2. **Chi-cuadrado sin intervalo**: no es un estimador de efecto, así que en
   lugar de IC95 se informa el valor p (1 g.l.). Con millones de reportes el
   p subdesborda a 0; en el reporte se muestra como `< 1e-300`.
3. **IC95 del PRR**: log-normal, SE = √(1/a − 1/(a+b) + 1/c − 1/(c+d)).
   **IC95 del ROR**: Woolf, SE = √(1/a + 1/b + 1/c + 1/d). Cuantil normal
   1,959964.
4. **IC del BCPNN**: versión de Norén et al. 2013,
   IC = log2((O + ½)/(E + ½)), con intervalo de credibilidad desde los
   cuantiles de la Gamma(O + ½, E + ½). No usé la versión original de Bate
   1998 (priors Beta y aproximación de la varianza): la de 2013 es la
   formulación más reciente de los mismos autores y es más fácil de explicar. Un test
   comprueba que IC025 coincide con la aproximación cerrada de Norén
   (IC − 3,3(O+½)^−½ − 2(O+½)^−3/2) dentro de 0,15.
5. **a = 0**: se acepta. PRR y ROR valen 0 y sus intervalos son NaN (no se
   puede tomar log 0). El IC sí está definido gracias al shrinkage.
6. **d = 0** también se rechaza (además de b = 0 y c = 0, que pedía la
   consigna): deja el intervalo del ROR indefinido, y en FAERS real indica un
   error de consulta.
7. **"a > a+b"**: con celdas no negativas es imposible en la tabla misma, así
   que la validación vive en `Table2x2.from_marginals(a, n_drug, n_event, N)`,
   que es como llegan los datos de la API. Ahí también se rechaza a > a+c y
   marginales que suman más que N.

### Datos (openFDA)

8. **Campo de droga**: `patient.drug.openfda.generic_name`, búsqueda por
   frase (no `.exact`). Consecuencia: "naproxen" incluye combinaciones como
   *esomeprazole magnesium and naproxen*, e "ibuprofen" incluye
   *ibuprofen and famotidine*. Ambas combinan el AINE con un gastroprotector,
   lo que podría atenuar las señales GI.
9. **Rol de la droga**: cuenta en cualquier rol (sospechosa, concomitante,
   interactuante). La alternativa habitual es solo sospechosa
   (`drugcharacterization:1`); no la implementé todavía.
10. **Evento**: un único Preferred Term de MedDRA con match exacto. Para
    tuberculosis eso deja afuera PTs como *pulmonary tuberculosis* o
    *latent tuberculosis* (ver tabla de sensibilidad arriba).
11. **N** = todos los reportes del endpoint `drug/event` (21 054 159 al
    2026-12-04). Los reportes cuyas drogas openFDA no pudo normalizar no
    tienen `openfda.generic_name` y caen en las filas "otra droga" aunque
    mencionen la droga; es un sesgo hacia el nulo, chico para drogas comunes.
12. **Sin deduplicación**: openFDA no deduplica casos (seguimientos y
    reportes de varias fuentes del mismo caso cuentan aparte).
13. **Clases de drogas** (`groups.py`):
    - anti-TNF: infliximab, adalimumab, etanercept, certolizumab pegol,
      golimumab;
    - AINEs: ibuprofen, naproxen, diclofenac, ketoprofen, indomethacin,
      piroxicam, meloxicam, celecoxib, ketorolac, etodolac, nabumetone,
      sulindac. **Excluí la aspirina** (en FAERS domina su uso antiagregante
      a dosis baja). Diclofenac incluye las formulaciones tópicas.
14. **Top-N**: el endpoint `count` se usa solo para ordenar los términos; el
    `a` de cada par se vuelve a pedir con la misma búsqueda que en el modo de
    par único, para que ambos modos den números idénticos.
15. **Términos MedDRA de la consigna**: hemorragia gastrointestinal →
    `GASTROINTESTINAL HAEMORRHAGE`, úlcera gástrica → `GASTRIC ULCER`,
    melena → `MELAENA` (MedDRA usa ortografía británica).

### Tests y fixtures

16. **Tolerancia de los valores "~X"** de AINEs: X ± 20 % relativo. La elegí
    yo; no hay una fuente que la justifique. Los valores observados quedaron
    a menos del 5 % del centro (2,38 vs 2,5; 6,33 vs 6,3; 4,13 vs 4,2), así
    que un ±10 % también pasaría. Además de rango, cada señal conocida tiene
    que cumplir los tres criterios (Evans, ROR e IC): pasan las cuatro.
17. **Fixtures**: se guarda solo el total (y los términos en las consultas
    `count`), no reportes individuales, con la consulta y la fecha de
    descarga. Son una foto del 2026-12-04: al correr
    `pytest --refresh-fixtures` los valores van a cambiar con la versión de
    FAERS y los tests de verdad conocida pueden moverse.
18. **El modo offline falla con un error claro** si falta una fixture, en vez
    de ir a la red. Así la CI nunca depende de la API.

### Repo

19. **Python**: tu sistema tiene 3.14; armé un entorno 3.12 local en
    `.venv312/` (ignorado por git) con mamba para correr los tests en la
    versión pedida. `requires-python = ">=3.12"`, la CI usa 3.12.
20. **Rama**: el repo no tenía commits; trabajé sobre `master` como estaba.
    La CI corre en cualquier rama, así que da igual para el workflow, pero si
    tu rama principal en GitHub va a ser `main`, renombrala antes del push
    (`git branch -m master main`).
21. **Licencia MIT** a tu nombre (en `pyproject.toml` y `LICENSE`).
    Cambiala si preferís otra.
22. **Sin badge de CI** en el README: necesito la URL del repo en GitHub.
23. **No escribí la capa de plausibilidad mecanística**, como pediste.

---

## Preguntas abiertas

1. ¿De qué publicación salen los rangos de PRR (anti-TNF + TB 6,9–7,5; AINEs
   2,5 / 6,3 / 4,2)? Con la fuente puedo alinear período, definición de clase
   y términos de evento.
2. ¿Qué querés hacer con el test de anti-TNF que falla (ver opciones arriba)?
3. ¿Qué propiedad querías para "aumentar d" (ver discrepancia arriba)?
4. ¿Contar la droga solo cuando es **sospechosa**? Es lo más habitual en
   farmacovigilancia y reduce el ruido de las concomitantes.
5. ¿Agrupar eventos (varios PTs, un HLT o una SMQ) en vez de un PT único? El
   código ya acepta varios PTs por evento (`event_query` con lista), pero el
   CLI todavía no lo expone.
6. ¿Incluir la aspirina en AINEs? ¿Excluir diclofenac tópico?
7. El modo `--top N` devuelve términos que no son eventos clínicos
   (con infliximab: `OFF LABEL USE`, `DRUG INEFFECTIVE`, `CONDITION AGGRAVATED`) y eventos que
   son en realidad la indicación (sesgo de indicación). ¿Filtramos una lista
   de PTs no clínicos?
8. ¿Querés tratamiento explícito del sesgo de enmascaramiento o del
   "competition bias" (p. ej. excluir de la fila comparadora las drogas con
   señales conocidas muy fuertes para el mismo evento)?
9. ¿Tolerancia del ±20 % para los valores aproximados te parece bien?

---
---

# Segunda tanda (2026-12-04)

## Tarea 1 — Rol de la droga

### ⚠️ El default quedó en `any`, no en `suspect` (desvío de la consigna)

**openFDA no puede filtrar el rol de una droga concreta con una consulta.**
`patient.drug` está indexado como un arreglo aplanado: `generic_name:"x" AND
drugcharacterization:1` encuentra reportes donde x aparece y *alguna* droga
es sospechosa. Medido:

| Droga         | Reportes | `AND drugcharacterization:1` |
|---------------|---------:|-----------------------------:|
| levothyroxine | 304 536  | 304 048 (99,8 %)             |
| omeprazole    | 453 751  | 452 194 (99,7 %)             |
| infliximab    | 247 395  | 247 321 (99,97 %)            |

Esa consulta no filtra casi nada y no da ningún error. No la usé.

La única forma exacta es **descargar los reportes y mirar el rol droga por
droga**, que es lo que hace `drug_role="suspect"` (`openfda.py`,
`classify_report`). Pero cuesta ~29 KB por reporte y, sin API key, openFDA
solo da 100 reportes por pedido (con `limit=1000` responde
`API_KEY_MISSING`) con un tope de ~1000 pedidos diarios. El numerador `a`
es viable (miles de reportes); el denominador `a+b` de una clase no:

| Necesario para suspect | Reportes | Descarga aprox. |
|---|---:|---:|
| anti-TNF (clase)       | 1 604 337 | ~46 GB |
| AINEs (clase)          | 775 835   | ~22 GB |
| infliximab             | 247 395   | ~7 GB  |

Con `suspect` como default, el CLI fallaría con cualquier droga de uso común
y con los cuatro pares conocidos. Por eso:

- `--drug-role {suspect,any}` existe y `suspect` es **exacto**, pero con un
  tope (`--max-download`, default 20 000 reportes). Si hay que bajar más, el
  CLI corta con `RoleNotFeasibleError` antes de descargar nada, explicando
  por qué.
- El **default es `any`**. El rol figura en cada salida (columna `drug_role`
  del CSV y encabezado de cada par en el Markdown), así que nunca queda
  implícito.
- Cambiar el default es una línea en `cli.py`, si conseguís una API key y
  aceptás el costo de descarga.

**Tests que se movieron al cambiar el default:** ninguno, porque el default no
cambió. Igual fijé `drug_role="any"` explícito en `test_known_truth.py` para
que un cambio futuro del default no los mueva sin aviso.

### Primer eje de sensibilidad: medición

**(a) Composición de rol del numerador en los cuatro pares conocidos**
(exacta: 18 842 reportes descargados y clasificados; 0 sin clasificar):

| Par                          | a (any) | droga sospechosa | solo concomitante/interactuante |
|------------------------------|--------:|-----------------:|--------------------------------:|
| anti-TNF + TUBERCULOSIS      | 5149    | 5082 (98,7 %)    | 67 (1,3 %)                      |
| AINEs + GI HAEMORRHAGE       | 6975    | 4950 (71,0 %)    | 2025 (29,0 %)                   |
| AINEs + GASTRIC ULCER        | 3709    | 2882 (77,7 %)    | 827 (22,3 %)                    |
| AINEs + MELAENA              | 3009    | 2422 (80,5 %)    | 587 (19,5 %)                    |

El PRR suspect de estos pares **no se pudo calcular**: falta el denominador
(ver tabla de costos). No estimé nada para rellenarlo.

**(b) PRR completo any vs suspect, para dos AINEs cuyo denominador sí entra
bajo el tope** (ketoprofeno 13 429 reportes; piroxicam 6 402):

| Droga + evento                      | any: a / a+b   | PRR any (IC95)    | suspect: a / a+b | PRR suspect (IC95)  | Cociente |
|-------------------------------------|---------------:|-------------------|-----------------:|---------------------|---------:|
| ketoprofeno + GI HAEMORRHAGE        | 125 / 13 429   | 2,34 (1,97–2,79)  | 59 / 5 645       | 2,63 (2,04–3,39)    | 1,12 |
| ketoprofeno + GASTRIC ULCER         | 92 / 13 429    | 7,61 (6,21–9,34)  | 58 / 5 645       | 11,40 (8,82–14,73)  | 1,50 |
| ketoprofeno + MELAENA               | 114 / 13 429   | 8,15 (6,79–9,79)  | 72 / 5 645       | 12,23 (9,71–15,39)  | 1,50 |
| piroxicam + GI HAEMORRHAGE          | 72 / 6 402     | 2,83 (2,25–3,56)  | 43 / 1 695       | 6,39 (4,75–8,58)    | 2,26 |
| piroxicam + GASTRIC ULCER           | 35 / 6 402     | 6,06 (4,35–8,43)  | 22 / 1 695       | 14,38 (9,49–21,78)  | 2,37 |
| piroxicam + MELAENA                 | 22 / 6 402     | 3,29 (2,16–4,99)  | 18 / 1 695       | 10,16 (6,41–16,08)  | 3,09 |

Lectura: solo el 42 % de los reportes de ketoprofeno y el 26 % de los de
piroxicam los tienen como sospechosos. Contar concomitantes diluye la señal
de 1,1 a 3,1 veces, coherente con lo que anticipabas. Esto queda codificado en
`tests/test_role_axis.py` (PRR suspect > PRR any en los seis casos).

### Decisiones

- **Sospechosa = `drugcharacterization` 1**. openFDA no separa sospechosa
  primaria de secundaria (FAERS crudo sí: PS/SS); 1 las incluye a las dos.
  Las interactuantes (3) quedan fuera, junto con las concomitantes (2).
- **Un reporte cuenta como "droga sospechosa"** si *alguna* entrada de
  nuestras drogas es sospechosa. En una clase, basta con que un miembro lo
  sea.
- **Emparejamiento de nombres** en el cliente: regex sobre los tokens del
  nombre, imitando la búsqueda por frase de openFDA. Validado: 0 reportes sin
  clasificar en 18 842.
- **Paginación** por `search_after` (header `Link`), sin el tope de
  `skip=25000`. Se verifica que el número de reportes descargados sea igual
  al total anunciado; si no, error.
- **Caché del modo suspect**: se guardan solo los conteos (`breakdown`), nunca
  los reportes. Las fixtures nuevas ocupan bytes.
- **Fixtures**: todas son de la misma foto (2026-12-04). No volví a bajar las
  agregadas de la primera tanda porque el default no cambió y son del mismo
  día. Un `pytest --refresh-fixtures` completo ahora hace ~450 pedidos (por
  las descargas de rol) y tarda ~20 min sin API key.

## Tarea 2 — Agrupamiento de términos del evento

Los grupos son datos: `src/faers_signal/data/event_groups.toml`. Cada grupo
tiene `description`, `terms` y `excluded` (lo que se dejó afuera a propósito,
con el motivo comentado). La CLI acepta un PT suelto o un nombre de grupo en
`--event`. Las salidas listan los PTs del grupo (columna `event_terms`).

### Tercer eje de sensibilidad: medición (rol any, foto 2026-12-04)

| Par | PT único: a / a+c | PRR (IC95) | Grupo: a / a+c | PRR (IC95) | Cociente |
|---|---:|---|---:|---|---:|
| anti-TNF + tuberculosis     | 5 149 / 12 855 | 8,10 (7,82–8,39) | 9 576 / 23 682   | 8,23 (8,02–8,45) | 1,02 |
| AINEs + hemorragia GI       | 6 975 / 83 674 | 2,38 (2,32–2,44) | 20 513 / 215 888 | 2,74 (2,71–2,78) | 1,15 |
| AINEs + úlcera gástrica     | 3 709 / 19 028 | 6,33 (6,11–6,56) | 5 158 / 25 524   | 6,62 (6,42–6,82) | 1,05 |
| AINEs + melena              | —              | —                | —                | —                | n/a  |

Lectura: agrupar casi duplica los casos de tuberculosis, pero el PRR cambia
un 2 %. Los PTs agregados tienen la misma desproporción que el PT genérico.
En hemorragia GI el efecto es mayor (+15 %), porque el grupo suma términos
como hematemesis y hemorragia de úlcera, más específicos del mecanismo de los
AINEs. **Este eje mueve el PRR mucho menos que los otros dos** y sobre todo
estrecha el intervalo. Melena es un PT único y no tiene grupo propio (está
incluida dentro de `gi_haemorrhage`).

### Decisiones

- **Formato TOML** (`tomllib` está en la biblioteca estándar desde 3.11):
  legible, admite comentarios para justificar inclusiones, y agregar un grupo
  no toca código.
- **Tuberculosis**: 15 PTs, latente incluida (lo mencionaste). La miliar no
  existe como PT en FAERS (es un LLT bajo `DISSEMINATED TUBERCULOSIS`).
  **Excluí los resultados de pruebas** (`TUBERCULIN TEST POSITIVE`, IGRA
  positivo, test de complejo M. tuberculosis positivo): son tamizaje, no
  enfermedad, y en pacientes que van a empezar anti-TNF se hacen por
  protocolo.
- **Hemorragia GI**: incluye hematemesis, melena y hematoquecia (signos de
  sangrado digestivo). **Excluí `RECTAL HAEMORRHAGE`** (43 004 reportes,
  muchos de causa local) porque dominaría el grupo.
- **Úlcera gástrica**: incluye `GASTRIC ULCER HELICOBACTER` (95 reportes)
  porque sigue siendo una úlcera gástrica. **Excluí `PEPTIC ULCER`**
  (localización no especificada) y `DUODENAL ULCER`. Si te parece, se podría
  hacer un grupo `peptic_ulcer` aparte.
- Todos los PTs se verificaron contra openFDA (existen en FAERS). Tres que
  probé no existen y no están: `MILIARY TUBERCULOSIS`,
  `TUBERCULOUS PERICARDITIS`, `DUODENAL HAEMORRHAGE`.

## Tarea 3 — Sensibilidad de clase como función

`faers_signal.sensitivity.class_sensitivity(client, drugs, event_terms,
class_label=..., drug_role=...)` devuelve un `ClassSensitivity` con:
- `class_result`: el par con la clase completa;
- `members`: un resultado por droga;
- `prr_min`, `prr_max`, `ratio` (máx/mín);
- `excluded`: los miembros que no entran al rango, con el motivo.

La lógica de resumen (`summarize`) es pura, sin red, y está testeada con
tablas calculadas a mano. Subcomando:
`faers-signal class-sensitivity --drug <clase> --event <PT|grupo>`.
Escribe `class_<clase>_<evento>.csv` (una fila `class` y una por `member`) y
el `.md`. Sin subcomando, el CLI sigue funcionando como antes (`pairs`).

### Segundo eje de sensibilidad: medición (rol any, foto 2026-12-04)

| Clase + evento | PRR clase | PRR mín (droga) | PRR máx (droga) | máx/mín |
|---|---|---|---|---:|
| anti-TNF + TUBERCULOSIS (PT)       | 8,10 | 3,08 (etanercept) | 16,04 (infliximab) | 5,20 |
| anti-TNF + tuberculosis_all (grupo) | 8,23 | 2,65 (etanercept) | 17,80 (infliximab) | 6,72 |
| AINEs + GASTROINTESTINAL HAEMORRHAGE | 2,38 | 0,94 (nabumetone, a=24) | 3,85 (indomethacin) | 4,10 |
| AINEs + GASTRIC ULCER              | 6,33 | 1,03 (nabumetone, a=6) | 7,61 (ketoprofen) | 7,37 |
| AINEs + MELAENA                    | 4,13 | 1,04 (nabumetone, a=7) | 8,15 (ketoprofen) | 7,83 |

Detalle por droga (anti-TNF + TUBERCULOSIS, PT único):

| Droga | a | a+b | PRR (IC95) |
|---|--:|--:|---|
| infliximab | 2 059 | 247 395 | 16,04 (15,30–16,81) |
| golimumab | 495 | 86 570 | 9,70 (8,87–10,61) |
| certolizumab pegol | 427 | 119 210 | 6,03 (5,48–6,64) |
| adalimumab | 1 567 | 724 555 | 3,90 (3,69–4,11) |
| etanercept | 1 062 | 597 169 | 3,08 (2,90–3,28) |

Lectura: el PRR de la clase anti-TNF es un promedio ponderado por volumen
de reportes. Adalimumab y etanercept suman 1,32 M de menciones frente a
1,60 M de reportes de la clase (un reporte puede mencionar más de un
anti-TNF), y tienen los PRR más bajos, así que la "señal de clase" (8,10) no
describe a ningún miembro: infliximab duplica ese valor y etanercept queda
en menos de la mitad. Hay una explicación biológica plausible (anticuerpos
monoclonales vs. proteína de fusión receptora), pero **no está en el
alcance de este repo** (es la capa mecanística que vamos a definir juntos).
También es posible un sesgo de notoriedad: la asociación con TB se
describió primero con infliximab (Keane et al., NEJM 2001), lo que pudo
estimular su reporte.

### Decisiones y advertencias

- **El cociente máx/mín usa estimaciones puntuales y no tiene en cuenta la
  precisión.** En AINEs el mínimo lo pone nabumetona con 6–24 casos, cuyo
  IC95 incluye 1. Un miembro chico con un PRR ruidoso puede inflar el
  cociente. No agregué un filtro por tamaño (sería otra decisión del
  analista), pero cada fila lleva su `a` y su IC para leerlo.
- **Miembros con a = 0** se reportan pero quedan fuera del rango (el cociente
  sería infinito), con el motivo en `range_note`. **Miembros con tabla
  inválida** también se listan con el motivo. Nada se descarta en silencio.
- **Bug encontrado y corregido:** con el grupo llamado `tuberculosis`,
  `--event TUBERCULOSIS` (el PT) se resolvía al grupo, porque la búsqueda
  ignora mayúsculas. El grupo se renombró a **`tuberculosis_all`** y el
  cargador ahora rechaza cualquier nombre de grupo igual a un PT conocido.
  Limitación: solo puede comparar contra los PTs listados en el TOML, no
  contra todo MedDRA.
- **CLI con subcomandos** (`pairs`, `class-sensitivity`). Si el primer
  argumento no es un subcomando se asume `pairs`, para que los ejemplos
  viejos sigan funcionando.

## Tarea 4 — Test de anti-TNF rehecho

- **Borrado:** `test_prr_en_rango_de_literatura[anti-TNF+tuberculosis]`
  (rango 6,9–7,5 sacado del README de otro repo). anti-TNF + TB sigue en el
  test de criterios (Evans, ROR e IC): pasa los tres.
- **Test A** (`test_A_prr_anti_tnf_clasicos_es_el_que_mide_el_pipeline`):
  lista escrita en el test (`infliximab, adalimumab, etanercept`, sin pasar
  por `groups.py`), PT `TUBERCULOSIS`, rol `any`. Valor esperado
  **6,828** = medición de este pipeline sobre las fixtures del 2026-12-04,
  después de la Tarea 1. Coincide con el 6,83 anterior porque el rol por
  defecto no cambió (ver Tarea 1); no lo copié de ahí, lo volví a medir.
  **Tolerancia ±0,0005**: solo el redondeo del valor escrito. Es un test de
  regresión sobre una foto fija. Si se regeneran las fixtures va a fallar, y
  tiene que fallar, porque avisa que los números cambiaron. La elegí por ese
  principio, no para que pase (con el valor exacto en disco pasaría con
  cualquier tolerancia).
- **Test B** (`test_B_infliximab_y_etanercept_difieren_mas_de_3_veces`):
  PRR infliximab / PRR etanercept > 3 (medido 16,04 / 3,08 = 5,2). Agregué una
  segunda aserción: los IC95 no se solapan (infliximab inferior 15,30 >
  etanercept superior 3,28), para que el hallazgo no dependa de estimaciones
  puntuales ruidosas.
- Docstring de `test_known_truth.py` actualizado: los valores de referencia
  de AINEs no tienen fuente verificada y el ±20 % es elección del proyecto.
- **Resultado: pytest 123/123 en verde.** No toqué ninguna tolerancia
  existente.

## Tarea 5 — Términos no clínicos en el top-N

- Lista explícita en `src/faers_signal/nonclinical.py`, en cuatro categorías:
  uso del producto/error de medicación, falta de eficacia, calidad del
  producto/dispositivo, y exposición sin evento. 22 términos. Los vi en
  rankings reales (infliximab, adalimumab, ibuprofeno) o son variantes
  directas de esos.
- **Por defecto** `--top N` devuelve N eventos *clínicos*: pide a la API N + 22
  términos (máximo 100, el tope sin API key) y saltea los no clínicos.
- **Nada se descarta en silencio.** Los términos salteados se imprimen en
  stderr, aparecen en la sección "excluidos del ranking" del Markdown y se
  guardan en `faers_<droga>_ranking.csv`: el ranking completo de la API con
  las columnas `non_clinical` e `included`. El CSV de resultados tiene la
  columna `non_clinical`.
- `--include-non-clinical` los analiza y los marca como `True`.
- Si se pide un término no clínico **explícitamente** con `--event`, se
  analiza (lo pidió el usuario), se marca, y se avisa en stderr.
- Si después de excluir quedan menos de N eventos clínicos, se avisa.

### Decisiones

- **Falta de eficacia** (`DRUG INEFFECTIVE`, `TREATMENT FAILURE`, …) entra en
  la lista, como pediste. Ojo: en farmacovigilancia regulatoria la falta de
  eficacia *es* reportable (p. ej. puede indicar un problema de calidad o de
  biosimilitud). Se excluye acá porque no es toxicidad.
- **No filtré `CONDITION AGGRAVATED` ni las indicaciones** (`RHEUMATOID
  ARTHRITIS`, `CROHN^S DISEASE`, `PSORIASIS`), que aparecen arriba en los
  anti-TNF. Son clínicas, pero confundidas por indicación: el paciente tiene
  la enfermedad por la que toma la droga. Filtrarlas exige saber la indicación
  de cada droga, que es otra capa. Queda como pregunta.
- **`DRUG INTOLERANCE`** quedó como clínico (describe una reacción, aunque
  vaga).
- openFDA escribe el apóstrofo como `^` (`CROHN^S DISEASE`). No lo toqué; lo
  anoto por si alguien busca `CROHN'S DISEASE` y no encuentra nada.

## Tarea 6 — README

- Nueva sección **"Sensibilidad del análisis"**, justo después del recuadro de
  causalidad y la tesis, con las tablas reales de los tres ejes y un resumen
  de una línea: la composición de la clase (hasta ×7,8) y el rol (hasta ×3,1)
  mueven el PRR mucho más que el agrupamiento (hasta ×1,15).
- El ±20 % quedó escrito como **elección del proyecto sin respaldo
  bibliográfico**, y los valores de referencia de AINEs como "sin fuente
  verificada".
- Fixtures: escrito que son una foto del 2026-12-04, que los números cambian
  al regenerarlas y que el Test A va a fallar a propósito cuando eso pase.
- Grupos de términos documentados como **listas propias, no SMQ**.
- Lista de no clínicos documentada por categoría, con enlace al código.
- Uso actualizado con subcomandos. Probé los ejemplos del README offline,
  incluido el de `--drug-role suspect` con piroxicam, y también el mensaje de
  error cuando el modo suspect no es viable (infliximab).
- En el eje de rol, el README usa ketoprofeno y piroxicam (las únicas drogas
  donde se pudo medir el PRR completo) y aclara que en los cuatro pares
  conocidos solo se midió el numerador.

## Tarea 7 — Limpieza

`git branch -m master main` hecho. Repetí la prueba de CI: clon limpio,
instalación **no editable** en un entorno 3.12 nuevo y pytest con la red
bloqueada. Resultado: 129/129. Lo verifiqué porque ahora el paquete incluye
un archivo de datos (`event_groups.toml`, declarado en `package-data`) que,
si faltara en el wheel, rompería la CI.

## Qué quedó superado de la primera tanda

No borré nada de arriba. Para leerlo con contexto:
- La sección "Conflicto: pytest en verde vs. dejar el test fallando" ya no
  aplica: el test de anti-TNF se reemplazó (Tarea 4) y pytest está en verde.
- La "Discrepancia: anti-TNF + tuberculosis" quedó resuelta por tu
  aclaración (el rango venía de un README) y por los tests A y B.
- Las preguntas 1 a 5 y 7 de la primera tanda están respondidas o
  convertidas en tareas. Siguen abiertas la 6 (aspirina, diclofenac tópico),
  la 8 (enmascaramiento) y la 9 (±20 %), retomadas abajo.

## Estado al cerrar esta tanda

- **pytest: 129 pasados, 0 fallados.** No se ajustó ninguna tolerancia.
- Tres ejes medidos y en el README.
- Desvío principal respecto de la consigna: **`--drug-role` tiene default
  `any`, no `suspect`** (ver Tarea 1). Ninguna otra tarea se desvió.

## Preguntas abiertas

1. **Rol de la droga.** ¿Cómo seguimos con `suspect`? Opciones:
   (a) dejar `any` por defecto, como está; (b) conseguir una API key (gratis)
   y aceptar descargas de GB para las clases; (c) pasar a los archivos
   trimestrales ASCII de FAERS (traen `role_cod` PS/SS/C/I por droga y son la
   fuente de los estudios publicados), lo que cambia la fuente de datos del
   proyecto. Mi recomendación: (c) si el eje de rol va a ser central;
   (a) si el foco sigue siendo openFDA.
2. **Cociente máx/mín de clase.** ¿Filtramos miembros con pocos casos (p. ej.
   a < 10) o reportamos además un cociente que tenga en cuenta los IC? Hoy
   nabumetona (6 casos) define el mínimo en AINEs.
3. **Indicaciones en el top-N.** `RHEUMATOID ARTHRITIS`, `CROHN^S DISEASE` y
   `CONDITION AGGRAVATED` aparecen arriba en los anti-TNF. ¿Agregamos una
   capa de indicación por droga para marcarlas como confusión por
   indicación?
4. **Falta de eficacia.** ¿Te parece bien excluirla del ranking? En
   farmacovigilancia de biológicos y biosimilares es una señal en sí misma.
5. **Grupos de términos.** ¿Revisás las exclusiones (`RECTAL HAEMORRHAGE`,
   tests de tamizaje de TB, `PEPTIC ULCER`)? ¿Querés un grupo
   `peptic_ulcer`?
6. **Aspirina y diclofenac tópico** en la clase AINEs (pendiente de la
   primera tanda).
7. **±20 %** de los AINEs: sigue siendo una elección sin fuente. ¿Lo
   reemplazamos por tests de regresión como el Test A (valor medido con
   tolerancia de redondeo)? Sería coherente con el giro del proyecto.
8. **Enmascaramiento** (pendiente de la primera tanda): con la sensibilidad de
   clase ya armada, sería natural medirlo como un cuarto eje (excluir de la
   fila comparadora las drogas con señal fuerte para el mismo evento).
9. **Subcomandos del CLI.** Mantuve la compatibilidad (sin subcomando =
   `pairs`). ¿La sacamos para simplificar?

---

# Tercera tanda (2026-12-04): eje de rol exacto con API key

Respuesta a la pregunta abierta 1: opción (b), API key. Corrección de mi
premisa anterior, que acepto: la key **no** arregla el filtro de
`drugcharacterization` (es una limitación del lenguaje de consulta) ni evita
recorrer los reportes. Lo que cambia es el límite: sin key, 1.000 pedidos por
día por IP y páginas de hasta 100 reportes; con key, 120.000 pedidos por día y
páginas de 1.000. El límite de 240 pedidos por minuto es el mismo.

## Tareas 1 y 3 — Recorrida en streaming, límite de pedidos y progreso

Van en un mismo commit porque son el mismo bucle: el límite de pedidos y el
progreso viven dentro de la recorrida página por página.

### Medición previa (con key, 2026-12-04)

- Página de 1.000 reportes de infliximab: **2,3 s**, 28,0 MB decodificados
  (llegan comprimidos con gzip). Página de 100: 2,8 s. El costo está en el
  servidor, no en el tamaño de la página.
- Con eso, 1,6 M de reportes son unas 1.600 páginas y **alrededor de una hora**.
  La aritmética del pedido se cumple.

### Hallazgo: el link "next" de openFDA no trae la api_key

La paginación por `search_after` sigue el header `Link`. La URL que devuelve
openFDA **no incluye** la `api_key`. El código anterior la seguía tal cual:
con key, las páginas a partir de la segunda habrían salido sin key y
`limit=1000` habría dado 403. Ahora `_with_key()` vuelve a poner la key en
cada pedido. Hay un test con un servidor falso que, igual que el real, omite
la key en el link.

### Qué cambió en el cliente

- **Streaming explícito.** `_pages()` es un generador: pide una página,
  devuelve sus reportes, y la página se descarta apenas se contaron. Como
  máximo hay **una página en memoria** (unos 28 MB de JSON). No usé un parser
  JSON incremental (ijson): agregaría una dependencia para bajar ese pico, y
  hoy no hace falta.
  - *Precisión sobre mi texto anterior:* la versión previa tampoco guardaba
    reportes en disco; los "46 GB" eran **tráfico**, no almacenamiento. Ese
    tráfico sigue existiendo (~29 KB por reporte). Lo que la key resuelve es
    que entre en una corrida razonable.
- **Punto de control.** Después de cada página se escribe
  `partial-<consulta>.json` con: conteos agregados, cuántos reportes se
  recorrieron, el total esperado, y el cursor de la página siguiente
  **sin la key**. Si la corrida se corta (red, Ctrl-C), repetir el comando la
  retoma. El archivo se borra al terminar. Solo se retoma si el total vivo de
  la API sigue siendo el mismo; si la base se actualizó en el medio, se
  empieza de cero. Esto no lo pediste: lo agregué porque una corrida de una
  hora que se pierde entera por un corte de red cuesta otra hora.
- **Total vivo.** El total contra el que se verifica que la recorrida esté
  completa se pide a la API en el momento, no a la caché. Un test lo
  encontró: con el total cacheado, un punto de control viejo se habría
  retomado sobre una base distinta.
- **Límite de 240 pedidos por minuto.** `RateLimiter` usa una ventana
  deslizante de 60 s. Con páginas de 2,3 s nunca se llega a ese límite, pero
  los conteos de `limit=1` sí podrían acercarse.
- **Reintentos.** Ante 429, 5xx y errores de red hay backoff exponencial
  (2, 4, 8… s, con tope de 120 s y 6 reintentos), y se respeta `Retry-After`
  si viene. Saqué la pausa fija de 0,3 s entre pedidos: el limitador la
  reemplaza.
- **Progreso.** Va por stderr: antes de empezar, una estimación (reportes,
  pedidos, GB, tiempo); durante la corrida, cuántos se recorrieron, el ritmo
  y el tiempo restante. Se actualiza cada 2 s en terminal y cada 30 s si la
  salida se redirige a un archivo.
- **`--max-download`.** El default pasó de 20.000 a 2.000.000 (~1 h 25 min),
  para que entren las dos clases. El tope ya no protege el disco, protege el
  tiempo: se verifica antes de pedir nada, con la estimación en el mensaje.

## Tarea 2 — La API key solo por variable de entorno

- **Única fuente:** `OPENFDA_API_KEY`. El CLI no tiene `--api-key`, a
  propósito: un argumento queda en el historial de la shell y en `ps`. El
  constructor del cliente acepta `api_key=` solo para que los tests usen una
  key falsa.
- **La key no queda escrita en ningún lado:**
  - no está en la URL cacheada, ni en el cursor del punto de control (se usa
    `strip_api_key`);
  - no aparece en los mensajes de error (`_redact`);
  - ante un error de red, la excepción original de `requests`, que trae la
    URL con la key, no se encadena (`raise ... from None`).
  Hay un test para cada uno de esos tres caminos.
- **Si falta la key,** el modo suspect corta con `ApiKeyMissingError` antes
  de pedir nada que no sea un conteo. El mensaje explica qué hacer: dónde
  pedirla, que es gratis y solo pide un email, y cómo exportarla. El CLI sale
  con código 2. Si el desglose por rol ya está en la caché, no hace falta key.
  Así los tests y la CI siguen corriendo sin key.
- **Los tests no ven la key real.** Un fixture `autouse` la borra del entorno
  de cada test. Solo `pytest --refresh-fixtures` la usa, y la lee una única
  vez al cargar `conftest.py`.
- **`.gitignore`:** `.env`, `.env.*`, `*.env`, `.envrc`, `*.key`,
  `*.secret`, `secrets/`, `.openfda*` y `openfda_key*`. También los puntos de
  control (`partial-*.json`, `*.tmp`), que guardan conteos parciales y no
  deben versionarse.
- **Test de fixtures:** ninguna fixture contiene `api_key` ni campos de un
  reporte crudo, y no hay puntos de control mezclados con ellas.
- Durante el trabajo, la key que me pasaste estuvo en un archivo con permisos
  600 en el scratchpad de la sesión, fuera del repo. Se le pasaba al proceso
  como variable de entorno.

## Tarea 5 — El titular del eje de clase, con piso de casos

Tenías razón: el titular decía ×7,8, pero ese número salía de AINEs + melena,
con nabumetona (7 casos) poniendo el mínimo. El ejemplo de anti-TNF da 5,2. El
titular y el ejemplo no eran del mismo par, y el titular era ruido.

- **`ClassSensitivity` informa dos cocientes.**
  - `ratio` (el principal): solo miembros con `a >= min_cases`.
  - `ratio_all`: todos los miembros con `a > 0`.
  Si menos de dos miembros llegan al piso, `ratio` es `None` y lo dice;
  no lanza error.
- **Piso por defecto: 30**, como pediste probar, y se cambia con
  `--min-cases`. Los miembros bajo el piso aparecen en la consola, en el
  Markdown (con su a y su IC95) y en el CSV, con el motivo en `range_note`.
- **Nombres:** `prr_min` y `prr_max` ahora son los del piso; los de todos los
  miembros pasaron a `prr_min_all` y `prr_max_all`. Es un cambio de API que
  no vale la pena encubrir con alias: el repo no tiene usuarios externos.

### Medición (rol any, foto 2026-12-04): cociente máx/mín según el piso

| Clase + evento | sin piso | ≥ 10 | **≥ 30** | ≥ 50 | ≥ 100 |
|---|--:|--:|--:|--:|--:|
| anti-TNF + TUBERCULOSIS | 5,20 | 5,20 | **5,20** | 5,20 | 5,20 |
| anti-TNF + tuberculosis_all | 6,72 | 6,72 | **6,72** | 6,72 | 6,72 |
| AINEs + GASTROINTESTINAL HAEMORRHAGE | 4,10 | 4,10 | **1,96** | 1,96 | 1,96 |
| AINEs + GASTRIC ULCER | 7,37 | 1,90 | **1,90** | 1,90 | 1,64 |
| AINEs + MELAENA | 7,83 | 5,45 | **5,45** | 5,45 | 4,64 |

- **Anti-TNF:** el resultado es robusto. Todos los miembros tienen cientos de
  casos y el piso no toca nada.
- **AINEs:** el piso sí importa. Entre 10 y 50 el resultado es estable; a 100
  vuelve a moverse, porque se caen miembros reales como etodolac, piroxicam o
  indometacina, no solo el ruido. Que 30 esté en medio de una meseta lo hace
  defendible, pero el número sigue dependiendo de una elección. Lo dice el
  README.
- **El titular del README pasa a "hasta ×5,5" (AINEs + melena, meloxicam 1,49
  frente a ketoprofeno 8,15).** Elegí el máximo de la tabla del README, que
  usa PT únicos. `anti-TNF + tuberculosis_all` da 6,72, más alto, pero mezcla
  el eje de agrupamiento con el de clase. Si preferís el máximo sobre todo lo
  medido, el titular sería ×6,7.
- **Lectura nueva:** sin el ruido, los AINEs son bastante homogéneos para
  hemorragia GI y úlcera gástrica (cociente ~2). La dispersión real de la
  clase está en melena y en los anti-TNF.
- **Test nuevo:** `test_hallazgo_en_aines_el_cociente_alto_lo_pone_el_ruido`
  verifica sobre las fixtures que, en AINEs + úlcera gástrica, el cociente
  pasa de más de 7 sin piso a menos de 2 con piso.
- Esto responde la pregunta abierta 2 de la segunda tanda: piso de casos sí;
  un cociente que use los IC, por ahora no.

## Tarea 6 — Sección propia sobre el filtro de `drugcharacterization`

- **Dónde está.** Es una sección de nivel 2 en el README, "El filtro de rol de
  openFDA falla en silencio", ubicada justo después de "Sensibilidad del
  análisis". La consigna anterior pedía que sensibilidad fuera lo primero
  después del recuadro, y lo dejé así. El eje 1 apunta a la sección nueva.
- **Evidencia nueva, más fuerte que el caso de levotiroxina:** comparé la
  consulta ingenua con el conteo exacto donde ya lo tenía.
  - Ketoprofeno: la consulta da 99,2 % sospechoso; exacto, 42,0 %.
  - Piroxicam: la consulta da 99,5 %; exacto, 26,5 %.
  - Piroxicam + melena: el PRR con la consulta "sospechosa" es 3,30, contra
    3,29 en cualquier rol. El exacto es 10,16. Es decir, la consulta da el
    mismo número que no filtrar. Con eso se explica en una línea por qué
    importa.
- **Tests nuevos (`tests/test_drugcharacterization.py`, 13 tests).** Fijan
  el comportamiento con fixtures de conteos, consultas de `limit=1` que
  agregué a las fixtures:
  - la consulta ingenua devuelve más del 99 % para 5 drogas;
  - el conteo exacto de ketoprofeno y piroxicam está por debajo del 43 % y
    del 27 %;
  - el PRR de la consulta ingenua coincide con el de cualquier rol (±1 %) y
    el exacto es más de 3 veces mayor;
  - en la celda `a` de 5 pares, la consulta ingenua nunca cuenta menos que
    el conteo exacto.
  Si openFDA cambiara la indexación a `nested`, estos tests fallarían a
  propósito.
- **Lo que afirmo y lo que no.**
  - Que el índice pierde qué rol corresponde a qué droga está demostrado por
    los números.
  - Que se debe a Elasticsearch con objetos no `nested` está escrito como
    "coincide con", no como hecho verificado: no vi la configuración del
    índice de openFDA.
  - El conteo exacto de la levotiroxina no lo medí (304 mil reportes); el
    README lo dice.

## Tarea 7 — Trabajo futuro: archivos trimestrales de FAERS

- Nueva sección "Trabajo futuro" del README, antes de Referencias. Ahí
  presento los archivos trimestrales ASCII como la vía para medir el eje de
  rol exacto a escala completa:
  - `role_cod` por droga (PS/SS/C/I), un filtro por fila;
  - deduplicación por `caseid`;
  - indicaciones desde `INDI`.
  También están los costos: normalizar nombres de droga, la transición
  AERS→FAERS de 2012 y el volumen. Los presento como segunda fuente de
  datos, no como reemplazo de openFDA.
- Agregué una línea con los otros pendientes (enmascaramiento, indicación,
  capa mecanística) apuntando a NOTAS. No avancé con ninguno.
- Un detalle que no verifiqué: si el `drugcharacterization = 1` de openFDA
  junta PS y SS. Por eso el README dice que los archivos trimestrales
  "permiten distinguir" sospechosa primaria de secundaria, sin afirmar qué
  hace openFDA internamente.

### Addendum a las Tareas 1 y 3: lo que enseñó la corrida real

- **Anti-TNF terminó bien** (1.604.337 reportes). El ritmo empezó en unos
  530 reportes/s y bajó durante la noche.
- **AINEs se cortó dos veces con `504 Gateway Time-out`.** La primera fue en
  el 70,1 % (544.000 de 775.835), tras agotar los reintentos. La segunda, al
  retomar, en la primera página.
  - **Diagnóstico.** No es una caída del servidor: un conteo simple responde
    en 1,2 s. Es *esa* página: a partir de ahí los reportes son enormes (100
    reportes = 50 MB; una página de 1.000 de piroxicam pesa 140 MB). El
    gateway de openFDA corta a los ~30 s, así que con `limit=1000` da 504 y
    con `limit=100` responde en 3,5 s.
  - **Arreglo: página adaptativa.** Ante un 504, el tamaño de página se
    divide por 4 sin agotar los reintentos (1000 → 250 → 62 → 15 → 10).
    Después de 5 páginas buenas se vuelve a duplicar. Como `search_after` es
    un cursor, cambiar `limit` no saltea ni repite reportes, y el chequeo
    final de que el total cierre lo garantiza igual. Hay 3 tests nuevos. El
    progreso muestra el tamaño de página cuando es menor a 1.000.
  - **Reintentos.** Para el resto de los errores (429, otros 5xx, red) el
    default pasó de 6 a 8 reintentos, unos 6 minutos de backoff en total.
  - **El punto de control funcionó como estaba pensado:** cada corte se
    retomó desde los 544.000 reportes ya contados, sin repetir trabajo.

## Tarea 4 — Eje de rol exacto en los cuatro pares conocidos

### Corrida

- Se recorrieron los dos denominadores con key, guardando el caché en las
  fixtures:
  - anti-TNF: 1.604.337 reportes;
  - AINEs: 775.835 reportes, con dos cortes por 504 retomados desde el punto
    de control (ver el addendum de las Tareas 1 y 3).
- Los numeradores ya estaban de la tanda anterior. Antes de empezar verifiqué
  que los totales vivos (N, ambas clases, las cuatro celdas `a`) fueran
  idénticos a los de las fixtures: misma foto del 2026-12-04.
- En ningún reporte de los dos denominadores la droga quedó sin clasificar
  (`unmatched = 0`).
- **Lo que pasa a las fixtures:** 2 archivos `roles-*.json` de unos 400 bytes
  cada uno, con solo los conteos.

### Resultado (foto 2026-12-04)

| Clase + evento | PRR any (IC95) | PRR suspect (IC95) | Cociente | a: % sospechosa | a+b: % sospechosa |
|---|---|---|--:|--:|--:|
| anti-TNF + TUBERCULOSIS | 8,10 (7,82–8,39) | 8,18 (7,89–8,47) | 1,01 | 98,7 | 97,2 |
| AINEs + GASTROINTESTINAL HAEMORRHAGE | 2,38 (2,32–2,44) | 3,78 (3,67–3,89) | 1,59 | 71,0 | 44,4 |
| AINEs + GASTRIC ULCER | 6,33 (6,11–6,56) | 10,73 (10,32–11,16) | 1,70 | 77,7 | 44,4 |
| AINEs + MELAENA | 4,13 (3,98–4,30) | 7,43 (7,12–7,75) | 1,80 | 80,5 | 44,4 |

- **Lectura.** Lo que mueve el PRR es el **denominador**, no el numerador.
  En AINEs, al pasar a solo sospechosa, el numerador pierde entre 20 % y
  29 % de los casos, pero el denominador pierde el 56 %. Más de la mitad de
  los reportes de AINEs los mencionan como concomitantes.
- **En los AINEs, los IC95 de any y suspect no se superponen.** Para
  anti-TNF sí se superponen: el rol es irrelevante en ese par.
- **Consecuencia para los tests de verdad conocida.** Los valores de
  referencia de los AINEs (~2,5; ~6,3; ~4,2) coinciden con el conteo en
  **cualquier rol**. Con `suspect`, los tres quedarían fuera del ±20 %. Esos
  tests siguen con `drug_role="any"` fijo y no los toqué. Lo dejo escrito
  porque sugiere que esos valores de referencia (de fuente no verificada)
  probablemente se calcularon sin filtrar por rol.

### Tests nuevos (`test_role_axis.py`)

- **Regresión del PRR suspect exacto de los cuatro pares:** 8,177; 3,781;
  10,733; 7,427. La tolerancia es de 0,0005, solo redondeo, con el mismo
  criterio que el Test A.
- **Desglose de los dos denominadores:** suma al total y `unmatched = 0`.
- **Hallazgo AINEs:** el cociente suspect/any está entre 1,5 y 1,9, y los IC
  no se tocan.
- **Hallazgo anti-TNF:** el cambio es menor al 2 % y los IC se superponen.

### Tests que se movieron

**Ninguno.** El default sigue en `any`; sumé tests y no cambié ninguno
existente.

### Default de `--drug-role`

Lo dejé en `any`. Ahora `suspect` es usable, pero exige una key y tarda
desde minutos hasta una hora o más, y eso no puede ser lo que pasa al
correr el comando sin opciones. Si lo querés en `suspect`, es una línea en
`cli.py`.

### README

- La tabla del eje 1 ahora muestra los cuatro pares exactos más el
  porcentaje de reportes sospechosos por clase. Las seis filas de
  ketoprofeno y piroxicam quedan como "drogas individuales".
- El resumen de los tres ejes quedó así:
  - clase: hasta ×5,5, con piso de 30 casos;
  - rol: ×1,6–1,8 en AINEs, hasta ×3,1 en una droga, ×1,01 en anti-TNF;
  - agrupamiento de términos: hasta ×1,15.
- Las secciones de instalación, uso y tests explican la key, el progreso, la
  forma de retomar una corrida y que el refresh completo tarda unas dos horas.

## Estado al cerrar esta tanda

- **pytest: 170 pasados, 0 fallados.** No se ajustó ninguna tolerancia.
- Los tres ejes están medidos y en el README, y el de rol es exacto en los
  cuatro pares.
- La key no está en el repo. Para verificarlo: `git log -p | grep -c <key>`
  tiene que dar 0. Las fixtures tienen un test que lo comprueba.

## Preguntas abiertas (nuevas)

1. **Titular del eje de clase:** ¿×5,5 (máximo en PT únicos) o ×6,7
   (incluye `tuberculosis_all`)? Elegí el primero.
2. **Piso de 30 casos:** es estable entre 10 y 50 y se mueve a 100. ¿Lo
   dejamos fijo o lo reportamos como curva?
3. **Valores de referencia de los AINEs:** dado que coinciden con el conteo
   en cualquier rol, ¿los reemplazamos por tests de regresión (pregunta 7
   de la segunda tanda)?
4. **Sensibilidad de clase en modo suspect:** cuesta una corrida por
   miembro, del orden de horas para las dos clases. ¿Vale la pena para
   cruzar los ejes de rol y clase?

---

# Tanda: archivos trimestrales ASCII de FAERS (2026-12-06)

Plan aprobado con cuatro respuestas: DuckDB sí; eliminados hasta el fin del
rango, configurable; droga solo en rol excluido -> "otra droga",
configurable; LAERS/FAERS como el mismo caso solo si la FDA lo documenta.
Agregados: `date_field` y `drug_match = "contains"`.

No se analizó ningún par del protocolo del estudio (semaglutida, GLP-1,
finasterida, SGLT2). Sobre datos reales solo se corrieron: la ingesta de
2012Q3, 2012Q4, 2026Q3 y 2019Q1–Q4 (estructura y conteos de filas), una
comparación de identificadores LAERS/FAERS, y el test lento
infliximab + tuberculosis (par ya analizado en el repo).

## Decisiones

- **Lectura en Python, no directo en DuckDB.** DuckDB 2.0.1 rechazó
  `drug12q4.txt` ("File is not latin-1 encoded", por el BOM) y no permite
  contar qué hace con las filas irregulares. Python lee línea por línea y
  cuenta cuatro cosas: `$` final de más, filas partidas, filas rechazadas
  (con muestra) y líneas leídas como latin-1. DuckDB solo escribe Parquet y
  consulta.
  - En los zips reales probados, líneas = filas + encabezado en las siete
    tablas, sin un solo rechazo.
  - En LAERS el 100 % de las filas tiene el `$` final de más.
- **Una fila corta seguida de una completa no se une con ella.** Se rechaza
  solo la corta. La primera versión unía las dos y perdía la buena; lo
  detectó un test.
- **Unidad de conteo:** el caso con `fda` y `latest_primaryid`; el reporte
  (cada versión de cada trimestre) con `none`.
- **Regla FDA.** Mayor CASEVERSION, después mayor FDA_DT, después mayor
  PRIMARYID (comparado como número) y, como último desempate, el trimestre
  más reciente. Ese último paso cubre la FAQ 29: la misma versión publicada
  en 2012Q4 y 2013Q1, "the latest record will contain the most complete
  information".
- **LAERS.** No tiene CASEVERSION (queda en NULL), así que la misma regla se
  reduce a mayor FDA_DT y, si empatan, mayor ISR. Se apoya en la FAQ 1:
  cada ISR es una versión del CASE, y "the latest ISR represented the most
  current information".
- **`deleted_cases` por defecto.** Es `range_end`, salvo con
  `dedup_rule = "none"`, donde pasa a `ignore`: un análisis "sin
  deduplicar" en un paper casi nunca aplica eliminados. El valor resuelto
  queda en el registro.
- **Eliminados y LAERS.** Las listas de eliminados son CASEID de FAERS y no
  se aplican a casos de LAERS si no se fusionan los espacios de números.
- **Período.** `quarters` define los archivos que se cargan. `date_field`
  y `period` filtran después de deduplicar, por la fecha de la versión
  elegida.
  - Fechas parciales: YYYYMM se ubica en el día 1 y YYYY en el 1 de enero,
    lo mismo que hacía LAERS (FAQ 3). Se cuentan.
  - `period` junto con `date_field = "quarter"` es un error, no se ignora.
- **`drug_fields`.** Lo pedido es `prod_ai_then_drugname`. Pero con
  "drug_names admite principios activos y marcas", una marca casi nunca
  está en PROD_AI y, con esa regla, solo coincidiría en filas sin PROD_AI.
  Por eso agregué `drug_fields = "both"`. El resultado informa cuántos
  casos coincidieron por cada campo.
- **Combinaciones.** PROD_AI se separa por `\` y alcanza con que coincida un
  componente (`include_combinations = true`). En DRUGNAME no se separa nada:
  no tiene separador estándar.
- **Comparador como lista.** Usa los mismos roles que la droga
  (`comparator_roles` configurable). Un caso con la droga y con un
  comparador va a la fila de la droga.
- **Filtros.** Un valor faltante excluye la unidad y se cuenta aparte del
  "fuera de rango".
  - LAERS no tiene OCCR_COUNTRY.
  - El REPORTER_COUNTRY de LAERS viene con nombre completo ("UNITED
    STATES"). FAERS usa ISO y desde 2021Q4 GENC (ASC_NTS). No mapeé nombres
    a códigos.
- **Rol DN.** "Drug Not Administered" existe desde 2024Q4 y se acepta en
  `roles`.
- **Fixtures sintéticas generadas en cada sesión**, sin zips versionados.
  Los trimestres intermedios van vacíos porque un rango exige todos los
  trimestres. La sesión de tests tarda unos 16 s, frente a 3 s antes.

## LAERS/FAERS: ¿el mismo número es el mismo caso? (pedido 4)

**No lo encontré documentado.** Por eso es configurable
(`merge_laers_faers`) y está apagado por defecto.

Dónde busqué:

- La página QDE de la FDA. No dice nada sobre números de caso.
- `README.doc` y `FAQs.doc` del zip 2012Q4, y `ASC_NTS.doc` del zip 2012Q4.
- `ASC_NTS.pdf` y `FAQs.pdf` del zip 2026Q3 (revisados en enero de 2025 y
  octubre de 2024).
- `README.doc` y `Asc_nts.doc` del zip 2012Q3.

Lo más cercano:

- **ASC_NTS, tabla G.** Mapea el CAMPO `CASE` de LAERS al campo `CASEID` de
  FAERS. Es una equivalencia de campos, no de valores.
- **FAQ 7.** "When we transferred LAERS data into the FAERS database...":
  los datos se migraron.
- **README de 2012Q3.** Habla de los casos futuros de FAERS: "When an event
  has a follow up report it will retain the same case number but have a
  new sequential version number".
- **En contra:** el ejemplo de la documentación LAERS es "ISR 3078140" y el
  de FAERS, "Case 3078140 version 1". Eso sugiere que en la migración un ISR
  pudo convertirse en número de caso.

Evidencia empírica, sin valor documental, de los zips 2012Q3 y 2012Q4:

- **13.021 `CASE` de LAERS reaparecen como `caseid` en 2012Q4.** En las
  muestras miradas coinciden la edad, el sexo y la fecha de evento, y el
  `init_fda_dt` es anterior a 2012.
- **4.732 ISR de LAERS también coinciden con algún `caseid` de FAERS.** Las
  numeraciones se cruzan.

Sugiere que los números de caso se conservaron, pero no lo demuestra.
**Pregunta abierta:** ¿alcanza esta evidencia para encenderlo en el estudio,
o lo preguntamos a la FDA?

## Bug encontrado por el test lento: listas de eliminados con otro nombre

- **Qué pasaba.** El patrón esperaba `DELETE19Q1.txt`, como en 2026Q3. Los
  zips de 2019 traen `deleted/ADR19Q1DeletedCases.txt`, y 2019Q1 trae
  además `deleted/AllDeletedCases.txt`, acumulativa, con 83.845 líneas. Se
  ignoraban **sin aviso**.
- **Arreglo.** Se reconoce cualquier `.txt` dentro de `deleted/` o con
  "delete" en el nombre, se aceptan varios por zip y se guarda de qué lista
  sale cada CASEID.
- **Además**, cualquier `.txt` no reconocido se informa como aviso.
- `PARSER_VERSION` pasó a 2, lo que cambia el hash de datos de los registros
  viejos (a propósito).
- **Efecto en 2019:** de 0 casos eliminados a 5.147.
- **Ojo con 2019Q1.** Con `range_end`, `AllDeletedCases.txt` entra en
  cualquier rango que termine en 2019Q1 o después. Es lo que estaba
  publicado; lo dejo dicho porque es una lista acumulativa histórica, no
  solo del trimestre.

## Test lento: infliximab + tuberculosis 2019, ASCII contra openFDA — FALLA

- **Configuración.**
  - ASCII: archivos 2019Q1–Q4, regla FDA, `fda_dt` en 2019, todos los
    roles, `contains INFLIXIMAB`.
  - openFDA: `receiptdate` en 2019, que es "Date that the most recent
    information in the report was received by FDA", según
    open.fda.gov/fields/drugevent.yaml. Así se compara la versión más
    reciente con la versión más reciente.
- **Resultado.** ASCII: a = 150, a+b = 19.682. openFDA: a = 76,
  a+b = 13.156. La tolerancia de ±15 % (elección del proyecto) **no se
  tocó**. El test queda fallando; como está fuera de CI, la CI sigue verde.
- **Diagnóstico.** Busqué los 150 CASEID en openFDA por `safetyreportid`.
  Están todos.
  - **75** cumplen la consulta de openFDA, que da 76.
  - **~47** tienen TUBERCULOSIS y una droga con `activesubstancename`
    INFLIXIMAB, pero **sin bloque `openfda`**, así que no tienen
    `generic_name`. Los nombres son `INFLIXIMAB, RECOMBINANT` (49 entradas),
    `REVELLEX`, `REMSIMA`, `BIO-MANGUINHOS INFLIXIMABE` e `INFLIXIMAB
    HOSPIRA`, productos y nombres que no están en el SPL de EE. UU.
  - **~28** tienen la última versión en 2020–2024: openFDA solo tiene la
    última, y su `receiptdate` queda fuera de 2019.
  - Los biosimilares por PROD_AI son 2 casos (INFLIXIMAB-DYYB). No explican
    nada.
- **Conclusión.** No es un error del pipeline ASCII. La búsqueda por
  `generic_name` de openFDA pierde alrededor del 31 % de los casos de este
  par por falta de armonización. Esto afecta también a las cifras de openFDA
  de este repo; ya estaba en Limitaciones ("solo se reconocen las drogas que
  openFDA pudo normalizar"), pero ahora tiene número.

**Preguntas abiertas:**

1. ¿Cambiamos el test por uno que compare lo comparable (por ejemplo, el
   conteo por `activesubstancename` en openFDA, o la intersección por
   `safetyreportid`)? ¿O lo dejamos fallando como documentación del
   hallazgo? No lo cambié: el pedido era conteo contra conteo.
2. ¿Vale la pena medir la falta de armonización de openFDA para las otras
   drogas del repo (anti-TNF, AINEs)? Sería un cuarto eje de sensibilidad
   ("fuente de datos").

## Otras preguntas abiertas

3. **REPORTER_COUNTRY de LAERS.** ¿Mapeamos los nombres a códigos ISO? Hoy
   un filtro `country = ["US"]` deja afuera todo LAERS con
   `reporter_country`, y con `occr_country` LAERS no tiene dato. Se informa
   como faltante, pero hay que saberlo.
4. **Reglas de deduplicación adicionales.** Algunos papers deduplican por
   coincidencia demográfica (fecha de evento, sexo, edad, país, drogas,
   PT). El registro de reglas lo admite, pero no lo implementé sin un paper
   concreto que fije los campos.
5. **Primer extracto de FAERS.** 2012Q4 cubre del 2012-08-28 al 2012-12-31
   e incluye reportes periódicos de julio y agosto de 2012 (README.doc
   2012Q4). Un rango 2012Q3–2012Q4 con `date_field = "quarter"` puede
   contar versiones de un mismo período en las dos bases.

## Estado al cerrar esta tanda

- pytest: **259 pasados**, 1 deseleccionado (el lento). Los 170 anteriores
  siguen en verde, sin tocar ninguno.
- `pytest -m slow --run-slow`: **1 fallado** (ver arriba).
- Datos reales en `~/.local/share/faers-signal/quarterly` (fuera del repo):
  zips 2019Q1–Q4 (~250 MB), sus Parquet y la caché de openFDA del test
  lento. En el scratchpad de la sesión quedaron, para borrar, los zips de
  2012Q3, 2012Q4 y 2026Q3 que usé para ver la estructura.

---

# Respuestas a las preguntas de la tanda de archivos trimestrales (2026-12-06)

## 1. Fusión LAERS/FAERS: queda apagada por defecto

Decisión del usuario: `merge_laers_faers = false` por defecto. La evidencia
empírica queda documentada en tres lugares: el docstring de
`quarterly/dedup.py`, la tabla de opciones del README y la sección "LAERS/FAERS" de
arriba.

- **A favor:** 13.021 `CASE` de 2012Q3 reaparecen como `caseid` en 2012Q4.
  En las muestras coinciden la edad, el sexo y la fecha de evento, y el
  `init_fda_dt` es anterior a 2012.
- **En contra de darlo por sentado:** 4.732 ISR de 2012Q3 también coinciden
  con algún `caseid` de 2012Q4.
- No hay documentación de la FDA que lo confirme.

## 2. Test lento: ahora por principio activo de los dos lados — sigue sin cerrar

Cambio pedido:

- **openFDA:** `patient.drug.activesubstance.activesubstancename:"infliximab"`.
- **ASCII:** `drug_fields = "both"`, `contains INFLIXIMAB`.
- **Sin cambios:** año 2019, `receiptdate` contra `fda_dt` (fecha de la
  versión más reciente), todos los roles, regla FDA y tolerancia de ±15 %.

**Resultado:**

| Fuente | a | a+b |
|---|--:|--:|
| ASCII | 150 | 19.682 |
| openFDA | 118 | 14.813 |
| Cociente | 0,79 | 0,75 |

Falla, y **lo dejé fallando**, sin cambiar la tolerancia ni el criterio de
fecha.

Por qué no cierra, con el desglose de la búsqueda caso por caso
(`safetyreportid`) de la tanda anterior:

- De los 150 casos de ASCII, **117** tienen en openFDA un `receiptdate` de
  2019 y la tuberculosis (75 con `generic_name` infliximab + 42 sin bloque
  `openfda`). openFDA cuenta 118: el cambio a principio activo recuperó
  justamente los casos sin armonizar.
- Los **33** restantes tienen su última versión en 2020 (16), 2021 (8),
  2022 (5), 2023 (3) o 2024 (1). openFDA solo guarda la última versión de
  cada caso; el ASCII de 2019 trae la versión de 2019.
- En `a+b` pasa lo mismo, y es razonable que el efecto sea mayor: un año de
  archivos acumula versiones que después se actualizaron. Además pesan los
  eliminados publicados después de 2019, que openFDA ya aplicó. No lo
  desglosé caso por caso: son 19.682 casos.

**Cómo podría cerrar, si lo querés** (no lo hice: cambia el criterio pedido):

- (a) cargar en ASCII también los trimestres posteriores (2020–2026) y
  aplicar todas las listas de eliminados; así la versión elegida es la
  última a hoy, como en openFDA;
- (b) comparar por `receivedate` (primera versión) contra `init_fda_dt`.

El hallazgo original (150 contra 76 por `generic_name`, con el desglose
75 / ~47 sin bloque `openfda` / ~28 actualizados después) queda arriba, en
la sección "Test lento" de la tanda anterior.

## 4. Países de LAERS: tabla de equivalencias a ISO 3166-1

- **Tabla:** `src/faers_signal/data/laers_countries.toml`, versión 1. Tiene
  132 nombres, sacados de los 133 valores distintos de `REPORTER_COUNTRY`
  en `aers_ascii_2012q3.zip`. Antes de escribirla verifiqué que las claves
  coincidan exactamente con esos nombres y que no haya códigos repetidos.
- **Sin equivalencia, a propósito:** "European Union" (1 reporte). EU no es
  un código asignado de ISO 3166-1. Casos dudosos que resolví:
  - "CROATIA (local name: Hrvatska)" -> HR;
  - "SLOVAKIA (Slovak Republic)" -> SK;
  - "SWAZILAND" -> SZ (hoy Eswatini, mismo código);
  - "MACEDONIA, THE FORMER YUGOSLAV REPUBLIC OF" -> MK;
  - "PALESTINIAN TERRITORY, OCCUPIED" -> PS;
  - "TAIWAN, PROVINCE OF CHINA" -> TW;
  - "CURACAO" -> CW.
- **Dónde se aplica:** al calcular (paso 1b de `compute_counts`), no al
  ingerir.
  - El Parquet conserva el valor original y no hace falta reingerir si la
    tabla cambia.
  - En la tabla de trabajo, el original queda en
    `reporter_country_original`.
  - El sha256 de la tabla va en `code.laers_country_map_sha256` de cada
    registro.
- **Nombres sin equivalencia:** conservan el nombre, así que un filtro por
  código los cuenta como "fuera" y no como "faltante". Se informan en
  `details.laers_country_map.unmapped` con su conteo de filas de DEMO
  (antes de deduplicar).
- **Sobre el dato real de 2012Q3:** 136.203 filas de LAERS. 135.858 se
  convirtieron, 344 vienen sin país y 1 queda sin equivalencia.
- **Límite:** solo vi los nombres de 2012Q3. Otros trimestres de LAERS
  (2004–2012) pueden traer nombres nuevos: aparecerán en `unmapped` y habrá
  que sumarlos a la tabla, subiendo la versión.
- **Fixtures:** el caso sintético L5001 pasó de "JAPAN" a "European Union",
  para cubrir un nombre sin equivalencia. No cambió ningún conteo de los
  tests existentes. Se sumaron 2 tests.

## 5. Deduplicación demográfica: no se implementa por ahora

Decisión del usuario. Las reglas siguen siendo `none`, `fda` y
`latest_primaryid`. Si se retoma, hace falta un paper de referencia que fije
los campos (fecha de evento, sexo, edad, país, drogas, PT) y el criterio de
coincidencia. `DEDUP_RULES` en `quarterly/dedup.py` admite agregar la regla
sin cambiar el resto.

## Estado al cerrar las respuestas

- pytest: 261 pasados y 1 deseleccionado (el lento). Son 2 tests nuevos,
  los de la tabla de países.
- El test lento sigue fallando: a = 150 contra 118. Ver el punto 2.

---

# Test lento: pasar a la fecha de la primera versión (2026-12-06)

## 1. Qué campo de fecha usaba el test

Lo verifiqué en `tests/test_quarterly_vs_openfda.py` (commit 31d8819):

- **openFDA:** `PERIOD = "receiptdate:[20190101 TO 20191231]"`. Según
  open.fda.gov/fields/drugevent.yaml, `receiptdate` es la fecha de la
  información MÁS RECIENTE.
- **ASCII:** `date_field = "fda_dt"`, es decir, el FDA_DT de la versión que
  elige la regla FDA dentro de 2019Q1–Q4.

Las dos fuentes usaban la fecha de la versión más reciente, no
`receivedate`. Por eso la explicación anterior ("openFDA solo tiene la
última versión y su `receiptdate` cae después de 2019") era coherente con
lo que el test filtraba. El punto 2 lo verifica caso por caso.

## 2. Los casos que faltaban en openFDA: revisión caso por caso

Para cada uno de los 150 casos de ASCII bajé de openFDA (por
`safetyreportid`) el `receivedate`, el `receiptdate`, la versión, si alguna
droga tiene `activesubstancename` con INFLIXIMAB y si figura TUBERCULOSIS.
Del lado de ASCII tomé `init_fda_dt` y `fda_dt` de la versión elegida.

- **openFDA cuenta, de esos 150, 117 casos** (receiptdate 2019 +
  infliximab + TB). Su total es 118: cuenta un caso más que no está entre
  los 150 de ASCII. Por eso los casos que faltan son **33**, no 32 (que es
  la diferencia neta 150 − 118).
- **Los 33 tienen el `receiptdate` después de 2019:** 16 en 2020, 8 en
  2021, 5 en 2022, 3 en 2023 y 1 en 2024. Es decir, se actualizaron después
  de 2019. Uno de ellos, además, ya no tiene TUBERCULOSIS en su última
  versión.
- **Primera versión:** 29 de los 33 se recibieron por primera vez en 2019.
  Los otros 4, antes: 2010, 2017 (2) y 2018. Están en los archivos de 2019
  por una actualización de ese año, y después volvieron a actualizarse.
- **`init_fda_dt` = `receivedate`:** coinciden exactamente (YYYYMMDD) en
  los 150 casos. Es la confirmación empírica de que son el mismo campo.

**Conclusión:** como el test filtraba por `receiptdate`, la explicación de
NOTAS ("se actualizaron después de 2019 y openFDA solo tiene la última
versión") es correcta. Solo corrijo el número: 33 casos, no 32 ni ~28. El
conteo de ~28 de la primera tanda salía de la búsqueda por `generic_name`.

Con `receivedate` contra `init_fda_dt` (punto 4) esos 29 casos de primera
versión en 2019 deberían volver a coincidir. Los 4 con primera versión
anterior a 2019 salen de los dos lados.

## 3. `date_field = "init_fda_dt"`

- **Nueva opción:** `date_field = "init_fda_dt"`, la fecha en que la FDA
  recibió la primera versión del caso. Se lee de la versión que eligió la
  deduplicación, como las otras fechas. LAERS no tiene ese campo, así que
  allí cuenta como fecha faltante (se informa, no se descarta en silencio).
- **Fixtures:** antes `init_fda_dt` copiaba el `fda_dt` de cada versión.
  Ahora es el `fda_dt` de la primera versión del caso, como en el dato
  real. Ningún conteo existente cambió.
- **Test nuevo:** el caso 1001 (primera versión en 2012Q4, versión elegida
  de 2019Q1) entra con `init_fda_dt` en 2012Q4 y no con `fda_dt`. En los
  fixtures, el período 2012Q4 da N = 5 con `init_fda_dt` y N = 4 con
  `fda_dt`.

## 4. Test lento con `init_fda_dt` contra `receivedate`: PASA

- **Configuración:** la misma de antes, salvo las fechas. openFDA filtra por
  `receivedate:[20190101 TO 20191231]` y ASCII por
  `date_field = "init_fda_dt"`, período 2019. Siguen igual: principio
  activo de los dos lados, todos los roles, regla FDA y tolerancia de
  ±15 %.

| | ASCII | openFDA | ASCII / openFDA |
|---|--:|--:|--:|
| a | 135 | 137 | 0,985 |
| a+b | 15.724 | 16.617 | 0,946 |

**Diferencia en `a`, caso por caso.** Crucé los `safetyreportid` de la
consulta de openFDA con los CASEID de ASCII. Coinciden 134.

Solo en openFDA (3):

- **15976328:** está en una lista de eliminados de 2019 (ASCII lo saca),
  pero openFDA lo sigue publicando, con la versión 2 de febrero de 2019.
- **16872340** (primera versión recibida el 2019-10-01) y **16939086**
  (2019-10-20): no aparecen en ningún archivo de 2019. Hipótesis, NO
  verificada porque no bajé 2020Q1: su primera versión entró a un extracto
  de 2020 por demora de procesamiento.

Solo en ASCII (1):

- **16030466:** en 2019 el PT era TUBERCULOSIS. Su versión 4 (recibida en
  enero de 2023) lo cambió a "Disseminated tuberculosis", así que openFDA
  ya no lo cuenta con el PT exacto.

**Diferencia en `a+b` (−5,4 %):** no la desglosé caso por caso (son unos
16.000). Las causas esperables son las mismas: casos recibidos a fines de
2019 que se publicaron en extractos de 2020, actualizaciones posteriores
que agregan infliximab, y diferencias en las listas de eliminados.
Pregunta abierta: ¿vale la pena bajar 2020Q1–Q2 para confirmar la
hipótesis de los extractos tardíos?

- pytest: 262 pasados, 1 deseleccionado (el lento).
- `pytest -m slow --run-slow`: 1 pasado.

---

# Verificación de los dos casos recibidos en octubre de 2019 (2026-12-06)

## 1. Bajé 2020Q1–Q2: la hipótesis se confirma, con una precisión

`faers_ascii_2020Q1.zip` y `faers_ascii_2020Q2.zip` se ingirieron sin
filas rechazadas.

| CASEID | Primera versión recibida (`init_fda_dt`) | Primer extracto donde aparece | Versiones en los extractos |
|---|---|---|---|
| 16872340 | 2019-10-01 | 2020Q1 | v3 (FDA_DT 2020-01-06) |
| 16939086 | 2019-10-20 | 2020Q1 | v14 (2020-03-30), y v17 (2020-06-05) en 2020Q2 |

- **Ninguna versión de estos casos está en un archivo de 2019.** Las
  versiones 1–2 del primero y 1–13 del segundo no salieron en ningún
  extracto.
- **Las versiones de 2020 ya traen lo que cuenta openFDA:** infliximab como
  PS y SS (INFLIXIMAB e INFLIXIMAB-DYYB, respectivamente) y el PT
  Tuberculosis.
- **No están en ninguna lista de eliminados** de 2019 ni de 2020Q1–Q2.

**Precisión sobre la hipótesis:** no es que "su primera versión entró a un
extracto de 2020". La primera versión no entró nunca. El caso se publicó
por primera vez en 2020Q1, con una versión posterior.

**Lo que dice la FDA.** `FAQs.pdf` del zip 2020Q1 (fechado 2020-04-29),
FAQ 2:

- "It is possible that a case being updated during a specific quarter to
  add a subsequent version to the Case will not appear in the QDE output
  for that particular quarter if it is not yet completed when the QDE
  output files are prepared. This case will appear in a subsequent output,
  most likely the following quarter."
- "Another scenario may occur where a version 2 of a case may result in
  not receiving a version 1 of the case. This would occur if version 1 is
  both received and updated within a quarter. In that case, only the
  latest, most current, version 2 will appear in the QDE extract."
- "In exceptional circumstances, cases may not show up in the extract in
  which they are expected. [...] In this situation the cases will show up
  in the next QDE extract."

Los dos casos encajan: se recibieron en 2019Q4, se estaban actualizando al
preparar ese extracto y salieron en el siguiente (2020Q1), solo con la
versión más reciente.

**La misma FAQ confirma la equivalencia de fechas que usa el test:** "users
can search for when the initial version of a case was received by FDA by
using the <receivedate> XML tag or the INIT_FDA_DATE ASCII field. The
<receiptdate> XML tag or the FDA_RCVD_DATE field in ASCII contains the FDA
received date of the individual Case."

**Consecuencia para estudios por fecha de primera recepción:** un período
que termina en un trimestre T necesita cargar también el extracto T+1, o se
pierden los casos recibidos en T que la FDA publicó tarde. El test lento no
lo hace (carga solo 2019Q1–Q4) y lo dejo así: ±15 % lo absorbe y el pedido
era el mismo año de los dos lados.

**Pregunta abierta:** ¿agregamos un aviso cuando `date_field =
"init_fda_dt"` y el rango cargado termina en el último trimestre del
período?

- Datos: 2020Q1–Q2 quedan en el directorio de datos, fuera del repo, junto
  a 2019.

## 2. Advertencia del README: desglose final, que suma 150

Recalculé el desglose de los 150 casos (fecha de la versión más reciente:
`receiptdate` contra `fda_dt`) con categorías excluyentes, en este orden:

| Categoría | Casos |
|---|--:|
| `receiptdate` 2019 + TB + `generic_name` infliximab (los cuenta openFDA) | 75 |
| `receiptdate` 2019 + TB + `activesubstancename` infliximab, sin `generic_name` | 42 |
| `receiptdate` posterior a 2019 (5 de ellos, además, sin `generic_name`) | 33 |
| **Total** | **150** |

- El total de openFDA es 76. El caso que no está entre los 150 es
  **15976328**, que figura en una lista de eliminados de 2019.
- La advertencia anterior decía "~47" y "~28". Esas cifras venían de una
  consulta que clasificaba primero por armonización y no excluía bien las
  categorías (y tenía 2 resultados ajenos a los 150). Ahora la advertencia
  aclara qué campo de fecha usa cada comparación y cita la comparación
  equivalente: 135 contra 137.

## Aviso de publicación tardía con `date_field = "init_fda_dt"`

Decisión del usuario: avisar, sin cargar el trimestre siguiente.

- **Cuándo avisa:** con `date_field = "init_fda_dt"` y el último trimestre
  cargado igual al último del período, o anterior. El aviso va a
  `details.warnings`, al reporte Markdown (como "Aviso") y a la consola.
  Cita la FAQ 2 y dice qué trimestre habría que cargar.
- **Estimación**, en `details.late_publication`, con los trimestres
  cargados solamente:
  - para cada trimestre Q anterior al último se cuentan los casos de FAERS
    con INIT_FDA_DT en Q que aparecen por primera vez en Q (a tiempo) y en
    Q+1 (tarde);
  - estimado = a tiempo en el último trimestre × tarde / a tiempo.
- **Límites de la estimación:**
  - es de casos de todo FAERS, antes de filtros, no por celda;
  - subestima, porque no cuenta los que salen dos o más trimestres
    después;
  - con un solo trimestre cargado no hay estimación: queda solo el aviso.

**Sobre 2019** (infliximab + TB, configuración del test lento):

- 6,06 % de los casos recibidos en 2019Q1–Q3 salió un trimestre tarde. Para
  2019Q4 estima unos **20.804** casos.
- Contraste, cargando también 2020Q1: N pasa de 1.409.225 a 1.425.640
  (+16.415 netos) y `a`, de 135 a **137**, que son los dos casos de octubre
  de 2019 (16872340 y 16939086).
- El neto real es menor que la estimación porque la versión de 2020Q1 de
  algunos casos cambia o los saca del período. El orden de magnitud
  coincide.

- pytest: 268 pasados, 1 deseleccionado. Son 6 tests nuevos: aviso sí y
  no, sin aviso con otras fechas, que no carga el trimestre siguiente,
  estimación con datos armados a mano y caso sin estimación posible.
