// PDF.js 3.11.174, served from the CRM (public/vendor/pdfjs, see its README).
const PDFJS_BASE = `${process.env.PUBLIC_URL || ""}/vendor/pdfjs/3.11.174`;

let pdfjsPromise = null;
/** PDF.js, loaded the first time a PDF is opened here. */
export function loadPdfJs() {
  if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
  if (!pdfjsPromise) {
    pdfjsPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = `${PDFJS_BASE}/pdf.min.js`;
      s.async = true;
      s.onload = () => {
        const lib = window.pdfjsLib;
        if (!lib) { pdfjsPromise = null; reject(new Error("The PDF viewer didn't start")); return; }
        lib.GlobalWorkerOptions.workerSrc = `${PDFJS_BASE}/pdf.worker.min.js`;
        resolve(lib);
      };
      s.onerror = () => { pdfjsPromise = null; reject(new Error("Couldn't load the PDF viewer")); };
      document.head.appendChild(s);
    });
  }
  return pdfjsPromise;
}
