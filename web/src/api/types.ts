import type { components } from "./schema";

type Schemas = components["schemas"];

export type DocumentOut = Schemas["DocumentOut"];
export type FindingOut = Schemas["FindingOut"];
export type PayableOut = Schemas["PayableOut"];
export type PayableState = Schemas["PayableState"];
export type SummaryOut = Schemas["SummaryOut"];
export type UploadOut = Schemas["UploadOut"];
export type DocumentKind = Schemas["DocumentKind"];
export type Problem = Schemas["Problem"];

export interface Installment {
  number: string;
  due_date: string;
  amount: string;
}
