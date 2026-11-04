# React interface

## Design decisions

RunSage is a daily planning workspace. The primary visual object is the week, with a selected workout beside it. A restrained cream-and-green palette keeps dense schedules readable; activity colors supplement text labels rather than carrying meaning alone. Typography and spacing establish hierarchy without decorative charts or invented readiness scores.

Training uses a seven-day calendar on wide screens and a vertical agenda on phones. Workout details, editing and feedback stay contextual. Plan separates setup, preview and explicit acceptance. Profile groups baseline measurements, running benchmarks and recurring commitments. Unknown measurements stay empty rather than becoming zero. Evidence and advanced actions use expandable sections so they remain available without competing with everyday tasks.

The React client talks to the existing Python domain services through a local HTTP API. Planning policies, database migrations and versioned persistence remain the source of truth. The existing Streamlit entry points are retained during compatibility verification.

## Local development

Install Node.js and the existing Python dependencies, then:

```sh
cd frontend
npm install
npm run dev
```

Run the Python API in another terminal using the instructions in the repository README. Vite proxies `/api` requests to the local Python process. For a single-server installation, build the frontend with `npm run build` and use the Python server to serve it.

The application remains a local single-user tool. This migration does not introduce public hosting or account authentication.

## Verification

The synthetic core suite passed (351 tests). API integration tests cover profile
revision conflicts, calendar CRUD and completion, plan preview/acceptance, manual
editing, offline explanations, outlook/history, and HTTP origin/static routing.
Browser checks cover mobile and desktop layouts, profile/workout saves, the full
plan wizard and acceptance, and offline assistant responses. Live model calls
were not exercised. The broader historical-data suite requires local processed
data, model outputs and reports that are absent on this Mac.
