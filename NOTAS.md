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
