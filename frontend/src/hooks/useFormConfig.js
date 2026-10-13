import { useEffect, useState } from "react";
import api from "@/lib/api";

/** The form this person sees for one module (`quick` or `detail`). The query lives in the URL because the GET cache is keyed by URL. */
export default function useFormConfig(module, mode, division = "", enabled = true) {
  const [state, setState] = useState({ loading: true, error: null, config: null });
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    setState({ loading: true, error: null, config: null });
    api.get(`/forms/${module}/config?mode=${mode}&division=${encodeURIComponent(division || "")}`)
      .then(({ data }) => live && setState({ loading: false, error: null, config: data }))
      .catch((e) => live && setState({ loading: false, error: e, config: null }));
    return () => { live = false; };
  }, [module, mode, division, enabled]);
  return state;
}
