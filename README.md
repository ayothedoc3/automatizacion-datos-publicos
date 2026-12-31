# Automatización de datos públicos · Public-data automation

> **Proyecto demo de Ayokunle Ademola-John – no es un contrato con un cliente**
> **Demo project by Ayokunle Ademola-John – not a client contract**

## Español

Flujo de trabajo programado que descarga, limpia y resume los datos de licitaciones públicas de la Plataforma de Contratación del Sector Público (PLACSP). Se ejecuta cada lunes a las 06:17 UTC (07:17 en Madrid en invierno) con GitHub Actions, y también puede lanzarse manualmente.

Elimina duplicados, clasifica los expedientes de los últimos siete días y genera un resumen bilingüe en Markdown y HTML, además de un CSV con los datos limpios. El flujo guarda los resultados en este repositorio.

Esto es un resumen informativo de demostración. Consulte siempre el anuncio oficial antes de presentar una oferta.

## English

A scheduled workflow that downloads, cleans and summarises public tender data from Spain's public procurement platform (PLACSP). It runs every Monday at 06:17 UTC (07:17 in Madrid in winter) with GitHub Actions and can also be started manually.

It removes duplicates, classifies records from the previous seven days and generates a bilingual Markdown and HTML summary, plus a CSV of cleaned data. The workflow commits the results to this repository.

This is an informational demonstration. Always check the official notice before submitting a bid.

## Resultados / Results

- [Último resumen / Latest summary](summaries/latest.md)
- [Índice HTML / HTML index](summaries/index.html)
- [Datos procesados / Processed data](data/processed)

GitHub muestra el código de los archivos HTML; descargue un archivo y ábralo en el navegador para verlo. / GitHub displays HTML files as source; download a file and open it in a browser to view it.

## Ejecutar en local / Run locally

Python 3.11 o superior / Python 3.11 or later.

```bash
pip install -r requirements.txt
python scripts/weekly_summary.py --days 7
```

Opciones / Options:

- `--max-pages 80`: número máximo de páginas del feed / maximum number of feed pages.
- `--keep-raw`: guarda el feed original en `data/raw/` / saves the original feed in `data/raw/`.
- `--from-dir data/raw`: reprocesa páginas guardadas / reprocesses saved pages.
- `--end`: fin del periodo en formato ISO / end of the period in ISO format.

## GitHub Actions

El archivo está en [.github/workflows/weekly-summary.yml](.github/workflows/weekly-summary.yml). Para usar una copia, active Actions y permita que el token del flujo escriba en el repositorio (Settings → Actions → General → Workflow permissions).
The workflow is in [.github/workflows/weekly-summary.yml](.github/workflows/weekly-summary.yml). To use a copy, enable Actions and allow the workflow token to write to the repository (Settings → Actions → General → Workflow permissions).

## n8n

Importe [n8n/placsp-resumen-semanal.n8n.json](n8n/placsp-resumen-semanal.n8n.json) en una instancia propia de n8n. El flujo descarga y analiza el feed y guarda resúmenes en Markdown y HTML. Antes de ejecutarlo, cambie las rutas de los nodos «Guardar Markdown» y «Guardar HTML» por una carpeta disponible en su instancia.

Import [n8n/placsp-resumen-semanal.n8n.json](n8n/placsp-resumen-semanal.n8n.json) into a self-hosted n8n instance. It downloads and parses the feed and saves Markdown and HTML summaries. Before running it, change the paths in the two "Guardar" (Save) nodes to a folder available on your instance.

## Fuente / Source

Plataforma de Contratación del Sector Público (PLACSP): https://contrataciondelsectorpublico.gob.es/
Feed Atom: https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom
