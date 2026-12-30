import { describe, expect, it } from "vitest";

import { regionNames, splitTitle, tidyName, tidyTitle } from "@/lib/titles";
import { TRANSLATORS } from "@/lib/i18n/translate";

const en = TRANSLATORS.en;

describe("tidyTitle", () => {
  it.each([
    [
      "RIQUALIFICAZIONE DELLA SCUOLA NEL COMUNE DI VERONA - PNRR M2C3. LOTTO II",
      "",
      "Riqualificazione della scuola nel comune di Verona - PNRR M2C3. Lotto II",
    ],
    ["SERVIZI ASSICURATIVI DI S.A.BA.R. PER L’ASL", "", "Servizi assicurativi di S.A.BA.R. per l’ASL"],
    ["TAGLIO BANCHINE A POPOLI TERME (DPI)", "COMUNE DI POPOLI TERME", "Taglio banchine a Popoli Terme (DPI)"],
    ["ECOCENTRI DEI COMUNI DELLA S.R.R. CATANIA", "", "Ecocentri dei comuni della S.R.R. Catania"],
    [
      "Igiene urbana nel Comune di PRIOLO GARGALLO, otto anni",
      "",
      "Igiene urbana nel Comune di Priolo Gargallo, otto anni",
    ],
    [
      "TRATTAMENTO DEI RIFIUTI NEI COMUNI GESTITI, ART. 71 D. LGS. 36/2023",
      "",
      "Trattamento dei rifiuti nei comuni gestiti, art. 71 d. lgs. 36/2023",
    ],
    ["Mensa del comune di Lucca", "", "Mensa del comune di Lucca"],
    ["Fornitura di 5 Scuolabus", "", "Fornitura di 5 Scuolabus"],
    ["ICT", "", "ICT"],
    ["", "", ""],
  ])("%s", (text, buyer, tidy) => expect(tidyTitle(text, buyer)).toBe(tidy));
});

it("writes buyer names", () => {
  expect(tidyName("COMUNE DI POPOLI TERME")).toBe("Comune di Popoli Terme");
  expect(tidyName("AZIENDA USL DI BOLOGNA")).toBe("Azienda USL di Bologna");
  expect(tidyName("Pavia Acque S.C.A R.L.")).toBe("Pavia Acque S.C.A R.L.");
  expect(tidyName("Comune di CANNOLE")).toBe("Comune di Cannole");
  expect(tidyName("INPS")).toBe("INPS");
});

it("splits the category from the title", () => {
  expect(splitTitle("Italia – Mobili – ARREDI – LOTTO UNICO PER UFFICI", null)).toEqual({
    category: "Mobili",
    name: "Arredi – lotto unico per uffici",
  });
  expect(splitTitle("Gara semplice", null)).toEqual({ category: "", name: "Gara semplice" });
  expect(splitTitle(null, null).name).toBe("Untitled notice");
});

it("names regions", () => {
  expect(regionNames(en, ["ITF35", "ITF33", "ITA"])).toBe("Campania");
  expect(regionNames(en, ["ITC4C", "ITH3"])).toBe("Lombardia, Veneto");
  expect(regionNames(en, ["ITC1", "ITC4", "ITH3"])).toBe("3 regions");
  expect(regionNames(en, ["ITA"])).toBe("");
});
