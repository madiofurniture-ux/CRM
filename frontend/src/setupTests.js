// CRA's jsdom has no TextEncoder / TextDecoder; react-router 7 needs them as soon as it loads.
import { TextEncoder, TextDecoder } from "util";

if (typeof global.TextEncoder === "undefined") global.TextEncoder = TextEncoder;
if (typeof global.TextDecoder === "undefined") global.TextDecoder = TextDecoder;
