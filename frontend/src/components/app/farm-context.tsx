"use client";

import { createContext, type ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { FarmWriteScope, useDemoAccount } from "@/components/demo-access";
import type { DemoFixture } from "@/components/demo-cases";
import { CROPS } from "@/components/farm/crops";
import { api } from "@/lib/api";

export type Farm = {
  id: string; name: string; crop: string; planted_on: string | null; repeat_cropping: boolean;
  cultivation?: "노지재배" | "시설재배";
  /** Shared demo farm (no visitor owner). Absent on older servers. */
  shared?: boolean;
  /** The current account may change this farm. Absent on older servers. */
  editable?: boolean;
};
const ANALYZED_CROPS = CROPS.filter((crop) => crop.analyzed);

export type NewFarm = { name: string; repeat_cropping: boolean; cultivation: "노지재배" | "시설재배"; crop?: string };

type FarmState = {
  farms: Farm[];
  selected: string;
  farm: Farm | undefined;
  fixture: DemoFixture | null;
  fixtureError: string;
  loading: boolean;
  error: string;
  selectFarm: (id: string) => void;
  addFarm: (input: NewFarm) => Promise<Farm>;
  reload: () => void;
};

const STORAGE_KEY = "fields-clue-selected-farm";
const FarmContext = createContext<FarmState | null>(null);

export function useFarms(): FarmState {
  const value = useContext(FarmContext);
  if (!value) throw new Error("FarmProvider가 필요합니다.");
  return value;
}

function remembered() {
  try { return sessionStorage.getItem(STORAGE_KEY) || ""; } catch { return ""; }
}

function remember(id: string) {
  try {
    if (id) sessionStorage.setItem(STORAGE_KEY, id);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch { /* Selection still works without browser storage. */ }
}

/** Farms, the selected farm and the synthetic demo fixture, shared by every tab. */
export function FarmProvider({ children }: { children: ReactNode }) {
  const { role } = useDemoAccount();
  const [farms, setFarms] = useState<Farm[]>([]);
  const [selected, setSelected] = useState("");
  const [fixture, setFixture] = useState<DemoFixture | null>(null);
  const [fixtureError, setFixtureError] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const generation = useRef(0);

  const selectFarm = useCallback((id: string) => { setSelected(id); remember(id); }, []);

  const fetchFarms = useCallback(() => {
    const request = ++generation.current;
    return Promise.all([
      api<Farm[]>("/farms"),
      api<DemoFixture | null>("/demo/fixture").then(
        (value) => ({ value, error: "" }),
        () => ({ value: null, error: "예시 밭 안내를 불러오지 못했어요. 기존 밭은 선택할 수 있어요." }),
      ),
    ]).then(([next, demo]) => {
      if (request !== generation.current) return;
      setFarms(next); setFixture(demo.value); setFixtureError(demo.error); setError("");
      const previous = remembered();
      const pinned = demo.value && next.some((farm) => farm.id === demo.value?.farm_id) ? demo.value.farm_id : "";
      const owned = next.filter((farm) => farm.shared === false && farm.editable);
      // A farmer with several farms picks one first (FarmChooser); with one, it opens directly.
      const initial = next.some((farm) => farm.id === previous) ? previous
        : role === "visitor" && owned.length > 1 ? ""
        : role === "visitor" && owned.length === 1 ? owned[0].id
          : pinned ? pinned
            : next.length === 1 ? next[0].id : "";
      setSelected(initial); remember(initial);
    }, (failure: Error) => {
      if (request === generation.current) setError(failure.message);
    }).finally(() => { if (request === generation.current) setLoading(false); });
  }, [role]);

  useEffect(() => { void fetchFarms(); }, [fetchFarms]);
  const reload = useCallback(() => { setLoading(true); void fetchFarms(); }, [fetchFarms]);

  const addFarm = useCallback(async (input: NewFarm) => {
    // The crop comes from the crops the app can analyse (CROPS.analyzed), not a fixed name.
    const crop = input.crop ?? ANALYZED_CROPS[0].label;
    const farm = await api<Farm>("/farms", { method: "POST", body: JSON.stringify({ ...input, crop }) });
    setFarms((old) => [...old, farm]);
    selectFarm(farm.id);
    return farm;
  }, [selectFarm]);

  const current = farms.find((item) => item.id === selected);
  const value: FarmState = {
    farms, selected, farm: current, fixture, fixtureError,
    loading, error, selectFarm, addFarm, reload,
  };
  return <FarmContext.Provider value={value}>
    <FarmWriteScope editable={current ? current.editable !== false : true}>{children}</FarmWriteScope>
  </FarmContext.Provider>;
}
