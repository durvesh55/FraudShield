import { z } from "zod";

/** The same rule the server applies. */
export const password = z.string().min(12, "Use at least 12 characters").refine((p) => [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(p)).length >= 3, "Mix at least three of: lowercase, uppercase, digits, symbols");
export const newPassword = z.object({ password, confirm: z.string() }).refine((v) => v.password === v.confirm, { path: ["confirm"], message: "The passwords do not match" });
