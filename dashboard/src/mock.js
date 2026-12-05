// Sample data for local development, following the AGENTS.md data contract
// exactly. Coordinates sit around Taman Sri Muda, Shah Alam (~3.048, 101.535).
// Timestamps are plain Date objects here; real Firestore uses server timestamps.
//
// This is used by useLiveData when VITE_FIREBASE_PROJECT_ID is empty.

const t = (iso) => new Date(iso)

export const mockCases = [
  {
    id: 'case-1',
    people: 4,
    needs: ['elderly', 'child'],
    landmark: 'Surau near Jalan Anggerik',
    summary_en: 'Family of four stranded on the first floor, water still rising.',
    original_text: 'Tolong, air masuk rumah, ada warga tua dan budak kecil.',
    language: 'mixed',
    location: null,
    location_status: 'uncertain',
    candidates: [
      { name: 'Taman Sri Muda Blok A', lat: 3.0491, lon: 101.5338 },
      { name: 'Surau Jalan Anggerik', lat: 3.0472, lon: 101.5361 },
    ],
    trust: {
      score: 0.62,
      signals: [
        { label: 'Shared live location earlier', effect: '+' },
        { label: 'Landmark matches map', effect: '+' },
        { label: 'No photo attached', effect: '-' },
      ],
    },
    status: 'needs_info',
    merged_into: null,
    report_ids: ['report-1'],
    chat_id: '601122233344',
    current_plan_id: null,
    created_at: t('2026-12-05T14:10:00'),
    updated_at: t('2026-12-05T14:12:00'),
    dispatched_at: null,
  },
  {
    id: 'case-2',
    people: 1,
    needs: ['medical'],
    landmark: 'Kedai runcit Pak Mat',
    summary_en: 'Single adult, diabetic, out of insulin, water at waist height.',
    original_text: 'Need help, diabetic, insulin habis, air paras pinggang.',
    language: 'mixed',
    location: { lat: 3.0458, lon: 101.5327 },
    location_status: 'located',
    candidates: [],
    trust: {
      score: 0.25,
      signals: [
        { label: 'New sender, first message', effect: '-' },
        { label: 'Location far from reported landmark', effect: '-' },
        { label: 'Describes a specific need', effect: '+' },
      ],
    },
    status: 'new',
    merged_into: null,
    report_ids: ['report-2'],
    chat_id: '601199988877',
    current_plan_id: null,
    created_at: t('2026-12-05T14:20:00'),
    updated_at: t('2026-12-05T14:20:00'),
    dispatched_at: null,
  },
  {
    id: 'case-3',
    people: 6,
    needs: ['mobility', 'pregnant'],
    landmark: 'Taman Sri Muda Dewan Serbaguna',
    summary_en: 'Six people including a pregnant woman and a wheelchair user on a rooftop.',
    original_text: 'Six of us on the roof, one pregnant, one in wheelchair, please hurry.',
    language: 'en',
    location: { lat: 3.0503, lon: 101.5352 },
    location_status: 'confirmed',
    candidates: [],
    trust: {
      score: 0.88,
      signals: [
        { label: 'Confirmed by field responder', effect: '+' },
        { label: 'Photo matches location', effect: '+' },
      ],
    },
    status: 'dispatched',
    merged_into: null,
    report_ids: ['report-3'],
    chat_id: '601233322211',
    current_plan_id: 'plan-3b',
    created_at: t('2026-12-05T13:40:00'),
    updated_at: t('2026-12-05T14:25:00'),
    dispatched_at: t('2026-12-05T14:25:00'),
  },
]

// Two plan versions for case-3. Version 1 routed from Staging A; version 2
// re-routed from Staging B after a road closed. current_plan_id points at v2.
export const mockPlans = [
  {
    id: 'plan-3a',
    case_id: 'case-3',
    version: 1,
    responder: 'vehicle',
    from_point: { name: 'Staging A', lat: 3.0556, lon: 101.5401 },
    path: [
      { lat: 3.0556, lon: 101.5401 },
      { lat: 3.0531, lon: 101.5377 },
      { lat: 3.0503, lon: 101.5352 },
    ],
    road_ids: ['33345429_1945764100', '33350295_33350313'],
    eta_min: 12,
    what_changed: '',
    reason: 'Shortest drivable route from the nearest staging point.',
    field_check_road_ids: [],
    created_at: t('2026-12-05T14:05:00'),
  },
  {
    id: 'plan-3b',
    case_id: 'case-3',
    version: 2,
    responder: 'vehicle',
    from_point: { name: 'Staging B', lat: 3.0421, lon: 101.5309 },
    path: [
      { lat: 3.0421, lon: 101.5309 },
      { lat: 3.0458, lon: 101.5327 },
      { lat: 3.0503, lon: 101.5352 },
    ],
    road_ids: ['33350351_1945764049', '33350352_33498761'],
    eta_min: 17,
    what_changed: 'Re-routed from Staging B after the Persiaran Budiman bridge closed.',
    reason:
      'Road 271724416_271724499 (Persiaran Budiman bridge) is closed; Staging B has a clear approach via Persiaran Sultan.',
    field_check_road_ids: ['33350352_33498761'],
    created_at: t('2026-12-05T14:24:00'),
  },
]

export const mockLog = [
  {
    id: 'log-1',
    time: t('2026-12-05T14:05:00'),
    case_id: 'case-3',
    actor: 'agent',
    tool: 'plan_route',
    summary: 'Planned vehicle route from Staging A, ETA 12 min.',
  },
  {
    id: 'log-2',
    time: t('2026-12-05T14:20:00'),
    case_id: 'case-2',
    actor: 'agent',
    tool: 'trust_score',
    summary: 'Scored new case at 0.25: new sender, location far from landmark.',
  },
  {
    id: 'log-3',
    time: t('2026-12-05T14:22:00'),
    case_id: null,
    actor: 'coordinator',
    tool: 'close_road',
    summary: 'Closed road 271724416_271724499 (Persiaran Budiman bridge) after field report.',
  },
  {
    id: 'log-4',
    time: t('2026-12-05T14:24:00'),
    case_id: 'case-3',
    actor: 'agent',
    tool: 'replan',
    summary: 'Re-routed from Staging B after bridge closure, ETA 17 min.',
  },
  {
    id: 'log-5',
    time: t('2026-12-05T14:25:00'),
    case_id: 'case-3',
    actor: 'coordinator',
    tool: 'dispatch',
    summary: 'Approved dispatch for case-3 on plan version 2.',
  },
]

export const mockMessages = [
  {
    id: 'message-1',
    case_id: 'case-1',
    chat_id: '601122233344',
    text: 'We see your message. A boat is on the way. Please stay on the highest floor and keep your phone dry.',
    language: 'en',
    status: 'waiting',
    created_at: t('2026-12-05T14:26:00'),
  },
]

// roads keyed by road_id. A road with no document is "verified open", so only
// non-default states are listed here.
export const mockRoads = [
  {
    id: '271724416_271724499',
    status: 'closed',
    set_by: 'coordinator',
    updated_at: t('2026-12-05T14:22:00'),
  },
  {
    id: '33350352_33498761',
    status: 'unverified',
    set_by: 'field',
    updated_at: t('2026-12-05T14:23:00'),
  },
]
