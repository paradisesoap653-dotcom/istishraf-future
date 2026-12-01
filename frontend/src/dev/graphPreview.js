// معاينة حيّة لتسمية الشبكة — تُستخدم للتحقق البصري فقط (لا تدخل الإنتاج)
import { createApp, h, ref } from 'vue'
import i18n from '../i18n'
import GraphPanel from '../components/GraphPanel.vue'

const ontology = {
  entity_types: [
    { name: 'MEDIA', label_ar: 'وسيلة إعلام', color: '#f97316' },
    { name: 'POLITICAL_ACTOR', label_ar: 'قائد سياسي', color: '#ef4444' },
    { name: 'HUMAN_RIGHTS_ACTIVIST', label_ar: 'منشط حقوق إنسان', color: '#a855f7' },
    { name: 'INTERNATIONAL_ORGANIZATION', label_ar: 'منظمة دولية', color: '#3b82f6' },
    { name: 'GOVERNMENT_AGENCY', label_ar: 'جهة حكومية', color: '#22c55e' },
    { name: 'LOCAL_GOVERNMENT', label_ar: 'حكومة محلية', color: '#eab308' },
    { name: 'PLATFORM', label_ar: 'منصّة', color: '#14b8a6' },
    { name: 'MILITARY_FACTION', label_ar: 'فصيل مسلح', color: '#8b5cf6' }
  ],
  edge_types: [
    { name: 'PRESSURES', label_ar: 'يضغط على' },
    { name: 'SUBORDINATE_TO', label_ar: 'يخضع لـ' },
    { name: 'MEDIATES_WITH', label_ar: 'يتوسّط مع' },
    { name: 'SEEKS_MEDIATION', label_ar: 'يطلب التوسّط' },
    { name: 'CONFLICT_WITH', label_ar: 'يتنازع مع' },
    { name: 'ENGAGES_WITH', label_ar: 'يتعامل مع' },
    { name: 'FUNDS', label_ar: 'يموّل' },
    { name: 'REPORTS_ON', label_ar: 'يغطّي' },
    { name: 'AFFILIATED_WITH', label_ar: 'منتسب إلى' },
    { name: 'WORKS_FOR', label_ar: 'يعمل لدى' }
  ]
}

const nodes = [
  { uuid: 'n1', name: 'Human Rights Activist', labels: ['HUMAN_RIGHTS_ACTIVIST'] },
  { uuid: 'n2', name: 'Transition Council', labels: ['GOVERNMENT_AGENCY'] },
  { uuid: 'n3', name: 'International Organizations', labels: ['INTERNATIONAL_ORGANIZATION'] },
  { uuid: 'n4', name: 'Nationalists', labels: ['POLITICAL_ACTOR'] },
  { uuid: 'n5', name: 'Sudanese Government', labels: ['GOVERNMENT_AGENCY'] },
  { uuid: 'n6', name: 'Organized Crime Groups', labels: ['MILITARY_FACTION'] },
  { uuid: 'n7', name: 'Al Jazeera', labels: ['MEDIA'] },
  { uuid: 'n8', name: 'Local Government', labels: ['LOCAL_GOVERNMENT'] },
  { uuid: 'n9', name: 'Social Media Platform', labels: ['PLATFORM'] }
]

const raw = [
  ['n1', 'n2', 'pressures'],
  ['n1', 'n5', 'pressures'],
  ['n1', 'n3', 'seeks mediation'],
  ['n1', 'n6', 'mediates with'],
  ['n1', 'n7', 'subordinate to'],
  ['n2', 'n4', 'conflict with'],
  ['n2', 'n7', 'engages with'],
  ['n3', 'n5', 'funds'],
  ['n4', 'n6', 'affiliated with'],
  ['n5', 'n8', 'works for'],
  ['n7', 'n9', 'reports on'],
  ['n6', 'n9', 'engages with'],
  ['n3', 'n4', 'mediates with'],
  ['n4', 'n9', 'pressures']
]

const edges = raw.map(([s, t, name], i) => ({
  uuid: 'e' + i,
  source_node_uuid: s,
  target_node_uuid: t,
  name,
  fact_type: name
}))

const graphData = { nodes, edges, node_count: nodes.length, edge_count: edges.length }

// نمرّر البيانات بعد التركيب: الرسم يتم في watcher على graphData
// (نفس سلوك التطبيق الحقيقي حين تصل البيانات من الخادم)
const data = ref(null)
const App = {
  render() {
    return h('div', { style: 'height:100%; padding:8px; box-sizing:border-box' }, [
      h(GraphPanel, { graphData: data.value, ontology, currentPhase: 3 })
    ])
  }
}

const app = createApp(App)
app.use(i18n)
app.mount('#app')
setTimeout(() => { data.value = graphData }, 50)
