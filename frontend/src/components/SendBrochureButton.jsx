import { useState } from "react";
import { BookOpen } from "lucide-react";
import ShareDialog from "@/components/CatalogueShare";
import { useAuth } from "@/context/AuthContext";

/** "Send brochure": opens the catalogue share dialog with MADIO's current brochure (Catalogues, type Brochure, for
 * customers & architects) already picked and the person filled in. The file itself stays in Catalogues (SharePoint);
 * the person gets a /c/<token> link that always opens the newest version and counts opens. No prices are involved.
 * Shown only with the documents view grant, which the catalogue routes need. */
export default function SendBrochureButton({ customer, architect, recipient, division, className = "lx-btn", label = "Send brochure", testid = "send-brochure" }) {
  const { canDo } = useAuth();
  const [open, setOpen] = useState(false);
  if (!canDo("documents", "view")) return null;
  return (
    <>
      <button type="button" className={`${className} inline-flex items-center gap-1`} onClick={() => setOpen(true)} data-testid={testid}>
        <BookOpen size={14} /> {label}
      </button>
      {open && (
        <ShareDialog preferKind="Brochure" title="Send the MADIO brochure" division={division}
                     customer={customer} architect={architect} recipient={recipient} onClose={() => setOpen(false)} />
      )}
    </>
  );
}
