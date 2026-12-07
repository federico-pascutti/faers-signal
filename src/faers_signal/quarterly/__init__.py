"""Archivos trimestrales ASCII de FAERS (FAERS Quarterly Data Extract).

Segunda fuente de datos, además de openFDA. Los mismos archivos que usa la
mayoría de los estudios publicados:

    download    bajar los zip de la FDA, con manifiesto (tamaño, sha256)
    ingest      normalizar cada trimestre a Parquet (columnas canónicas)
    dedup       reglas de deduplicación declarables
    study       configuración del estudio y tabla 2x2
    provenance  trazabilidad: configuración + hash de los datos de entrada

Los datos viven FUERA del repositorio, en un directorio configurable
(`--data-dir` o la variable de entorno FAERS_DATA_DIR).
"""
