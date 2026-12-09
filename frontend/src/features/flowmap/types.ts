// Shapes returned by the flow map preview API (backend/flowmap_routes.py). The schedule itself is always computed
// by the backend follower (backend/app/flowmap/follow.py); the app never works dates out itself.

export type FieldSpec = { valueType: string; choices?: string[]; unit?: string };

export type InputSpec = {
  id: string; name?: string | null; kind: string; valueType?: string | null;
  fields?: Record<string, FieldSpec> | null; choices?: string[] | null; unit?: string | null;
  dates: string[]; timeDates: string[]; recordedBy?: string[] | null; repeatable?: boolean; neededBy: string[];
};

export type AskSpec = {
  id: string; kind: string; text: string; answer?: FieldSpec | null; roles?: string[] | null; neededBy: string[];
};

export type StepSpec = {
  step: string; name?: string | null; kind: string; statuses: string[]; actualDate: "date" | "time"; dose?: string | null;
};

export type RequiredInputs = {
  inputs: InputSpec[]; studyInputs: InputSpec[]; asks: AskSpec[]; stepRecording: StepSpec[];
  reviewerQuestions: { id: string; text?: string | null }[]; siteSettings: { setting: string; why: string }[];
};

export type Because = {
  arrow: string | null; effect: string; quote?: string | null; page?: number | null; fromPiece?: string; newRule?: boolean;
  basis?: string;
};

export type Occurrence = {
  key: string; step: string; name?: string | null; kind: string; lane?: string | null; target: string | null;
  earliest: string | null; latest: string | null; status: string; projected: boolean; windowPending?: string;
  actual?: string; dose?: string; needs?: string[]; because?: Because[]; warnings?: string[];
  allowed?: [string, string][]; clock?: { from?: string; to?: string }; booked?: string;
  checks?: { check: string; status: string; needs: string[] }[]; toConfirm?: string[]; notBefore?: string;
  substitutedBy?: string; fromPiece?: string;
  /** Cancelled because the participant's participation ended. */
  ended?: boolean;
};

export type Clarification = { about: string; question: string; reason: string; quote?: string | null; page?: number | null };

export type FollowResult = {
  asOf: string; error?: string; occurrences: Occurrence[];
  lanes: { lane: string; run: number; start: string | null; projected: boolean; status: string; needs: string[] }[];
  holds: { arrow: string; from: string | null; resumed: string | null; outcome: string; deadline: string | null }[];
  reviewerQuestions: { id: string; text?: string | null; where: string[]; affectsThisSchedule: boolean }[];
  pendingApprovals: { arrow: string; ask: string; text?: string | null; since: string | null }[];
  clarifications: Clarification[]; corrections: { entry: string; replacedBy?: string; reason?: string }[];
  notes: string[];
  /** The built-in end of participation, once recorded (backend app/flowmap/participation.py). */
  participation?: { ended: string; reason?: string | null; details?: string | null; entry: string };
};

/** Something done at a visit, read from the protocol's schedule table (row name, its footnote, page, column). */
export type VisitActivity = { name: string; note?: string | null; page?: number | null; column?: string | null };
/** A protocol requirement the map links to a step (from traceability). */
export type StepRequirement = { id?: string | null; text: string };

export type GraphNode = {
  id: string; type: "lane" | "step" | "input" | "ask"; kind?: string; label: string; detail?: string;
  lane?: string | null; scope?: string; fromPiece?: string; source?: { page?: number; quote?: string };
  activities?: VisitActivity[]; requirements?: StepRequirement[];
};
export type GraphEdge = {
  id?: string; from: string; to: string | null; kind?: string; label?: string; studyWide?: boolean;
  source?: { page?: number; quote?: string };
};
export type Graph = {
  nodes: GraphNode[]; edges: GraphEdge[]; questions: { id: string; text?: string | null }[];
  conventions: Record<string, unknown>;
};

export type Problem = { code: string; where: string; message: string; blocking: boolean };
export type CheckResult = { blocking: number; problems: Problem[]; requiredInputs: RequiredInputs; graph: Graph };

export type Entry = {
  id: string; input: string; dates: Record<string, string>; fields: Record<string, unknown>; state?: string;
  supersedes?: string; reason?: string;
};
export type FlowRecord = {
  entries: Entry[];
  steps: { key: string; status: string; date?: string }[];
  answers: { ask: string; value: unknown; date: string; by: string }[];
  bookings: { key: string; date: string }[];
};
export type SiteSettings = { timezone?: string; workingDays?: string[]; holidays?: string[] };
export type FlowMap = Record<string, any>;
