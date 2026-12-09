import type { BrowserContext, Request } from '@playwright/test'

/**
 * The live check sends no telemetry count to CERT or PROD (the user's rule of
 * 9 Dec 2026: "lets not disturb PROD telemetry"; PWCI.09).
 *
 * The page posts its counts to fn_telemetry_record on pagehide, on a hidden tab
 * and every 30 s (src/lib/telemetry/attach.ts). The route is on the browser
 * context, not on the page, so it also stops the keepalive request that a page
 * sends while it closes. The page ignores the lost request (ADR-126, rule G2).
 */
export const TELEMETRY = '**/rest/v1/rpc/fn_telemetry_record*'

export interface TelemetryGuard {
  /** The telemetry requests that the guard stopped. */
  stopped: () => number
  /** The telemetry requests that got a response: each one is a defect of the check. */
  through: () => string[]
}

export async function blockTelemetry(context: BrowserContext): Promise<TelemetryGuard> {
  let stopped = 0
  const through: string[] = []
  await context.route(TELEMETRY, (route) => {
    stopped += 1
    return route.abort('blockedbyclient')
  })
  const isTelemetry = (request: Request) => request.url().includes('/rest/v1/rpc/fn_telemetry_record')
  context.on('requestfinished', (request) => {
    if (isTelemetry(request)) through.push(request.url())
  })
  return { stopped: () => stopped, through: () => [...through] }
}
