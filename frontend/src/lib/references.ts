// Official reference passages are shown for reading only, grouped by their source.

export type ReferenceSource = {
  id: string; title: string; url: string; browsable: boolean; publisher: string; license: string;
  license_status: "confirmed" | "unconfirmed";
  acquisition: "saved_copy" | "web_capture" | "file_download" | "api_response";
  acquisition_note: string; collected_at: string | null; source_date: string | null; loaded_at: string;
};
export type ReferenceResult = { passage_id: string; ordinal: number; locator: string; text: string; score: number; source: ReferenceSource };
export type ReferenceSearch = {
  status: "found" | "not_found" | "empty"; query: string; kind: "official_reference"; reviewed: false;
  notice: string; message: string; total: number; results: ReferenceResult[]; pesticide_lookup_url: string;
};

export function groupBySource(results: ReferenceResult[]) {
  const groups = new Map<string, { source: ReferenceSource; passages: ReferenceResult[] }>();
  for (const item of results) {
    const group = groups.get(item.source.id) ?? { source: item.source, passages: [] };
    group.passages.push(item);
    groups.set(item.source.id, group);
  }
  return [...groups.values()];
}
