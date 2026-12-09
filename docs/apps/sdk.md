# @attendance/sdk (TypeScript)

A typed client for the attendance API, generated from its OpenAPI schema and built on
[openapi-fetch](https://openapi-ts.dev/openapi-fetch/). Paths have no mount prefix, so the same
client works against the standalone service (`https://host/attendance`) and a Django host
(`https://host/api/v1/attendance`).

**Server-side only.** It carries a host API key or the host's own credentials; never bundle it
into browser code.

## Use

```ts
import { AttendanceApiError, createAttendanceClient } from "@attendance/sdk";

const attendance = createAttendanceClient({
  baseUrl: process.env.ATTENDANCE_URL!,   // where the app is mounted
  apiKey: process.env.ATTENDANCE_KEY!,    // host-scope key
});

// Today's board
const { data: summary } = await attendance.GET("/daily-records/summary/", {
  params: { query: { date: "2026-12-01" } },
});

// Keep staff in sync
await attendance.PUT("/people/by-external-id/{external_id}/", {
  params: { path: { external_id: "staff-42" } },
  body: { name: "Ann Wanjiru", department: "Lab", is_active: true },
});

try {
  await attendance.DELETE("/shifts/{id}/", { params: { path: { id } } });
} catch (e) {
  if (e instanceof AttendanceApiError && e.status === 400) {
    console.log(e.body); // {"detail": "This shift is assigned to people; …"}
  } else throw e;
}
```

A host that uses its own auth instead of an API key passes headers:

```ts
createAttendanceClient({
  baseUrl: "https://care360.example.org/api/v1/attendance",
  headers: { Authorization: `Bearer ${token}`, "X-Facility-ID": facilityId },
});
```

Types: `import type { Schemas } from "@attendance/sdk"`, then `Schemas["AttendanceDailyRecord"]`.

## Develop

```bash
cd packages/sdk
npm install
npm run schema      # regenerate openapi.yaml from the Django app (needs Python env from plan 1)
npm run generate    # openapi.yaml → src/schema.d.ts
npm test && npm run build
```

`openapi.yaml` and `src/schema.d.ts` are committed so the SDK builds without Python.
