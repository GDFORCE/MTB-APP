/** The departments sign-up always offers, and the rule for "is this the same department?".
 *  The server follows the same list and rule (backend/master_data.py); change both together. */
export const DEFAULT_DEPARTMENT_OPTIONS = [
  "Emergency Medicine", "Internal Medicine", "General Surgery", "Critical Care / Intensive Care",
  "Cardiology", "Gastroenterology", "Pulmonology", "Nephrology", "Neurology", "Endocrinology",
  "Haematology", "Infectious Diseases", "Allergy & Immunology", "Clinical Pharmacology", "Medical Genetics",
  "Orthopaedic Surgery", "Neurosurgery", "Cardiothoracic Surgery", "Urology", "Otolaryngology (ENT)",
  "Vascular Surgery", "Plastic & Reconstructive Surgery", "Colorectal Surgery", "Transplant Surgery", "Paediatric Surgery",
  "Paediatrics", "Obstetrics & Gynaecology (OB/GYN)", "Geriatrics", "Family Medicine",
  "Oncology", "Dermatology", "Psychiatry", "Rheumatology", "Ophthalmology", "Physical Medicine & Rehabilitation",
  "Radiology", "Nuclear Medicine", "Pathology", "Anaesthesiology", "Pain Medicine", "Palliative Care", "Sleep Medicine",
];

/** No capitals, spaces or punctuation, and "&" read as "and". */
export function departmentKey(value: string): string {
  return value.normalize("NFKC").toLowerCase().replace(/&/g, "and").replace(/[^\p{L}\p{M}\p{N}]/gu, "");
}

/** The listed department that is the same as what was typed, as it is written in the list. */
export function sameDepartment(typed: string, listed: string[]): string | undefined {
  const key = departmentKey(typed);
  return key ? listed.find((value) => departmentKey(value) === key) : undefined;
}

export function withoutDuplicates(values: string[]): string[] {
  const seen = new Set<string>();
  return values.filter((value) => {
    const key = departmentKey(value) || value;
    return !seen.has(key) && !!seen.add(key);
  });
}
