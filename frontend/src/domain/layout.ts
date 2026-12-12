import type { RouteModel } from './graph'

export const NODE_WIDTH = 280
export const NODE_HEIGHT = 176
/** Cards of the directions and stages views: the same box for every card. */
export const SUMMARY_WIDTH = 260
export const SUMMARY_HEIGHT = 132
/** A stage card in the small copy of the route on the home page. */
export const MINI_WIDTH = 170
export const MINI_HEIGHT = 78

export type Positions = Record<string, { x: number; y: number }>

/**
 * Computes node positions with ELK (layered, left to right). The server never sends coordinates.
 * Rejects when the layout cannot be computed: the caller then shows the list.
 * ELK is loaded on demand: it is large and the list view does not need it.
 */
export async function layoutGraph(nodes: { id: string; width: number; height: number }[], edges: { from: string; to: string }[]): Promise<Positions> {
  const { default: ELK } = await import('elkjs/lib/elk.bundled.js')
  const elk = new ELK()
  const graph = await elk.layout({
    id: 'route',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.layered.spacing.nodeNodeBetweenLayers': '72',
      'elk.spacing.nodeNode': '28',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
    },
    children: nodes,
    edges: edges.map((edge, index) => ({ id: `edge-${index}`, sources: [edge.from], targets: [edge.to] })),
  })
  const positions: Positions = {}
  for (const child of graph.children ?? []) {
    if (child.x === undefined || child.y === undefined) throw new Error(`No position for node ${child.id}`)
    positions[child.id] = { x: child.x, y: child.y }
  }
  if (Object.keys(positions).length !== nodes.length) throw new Error('Layout lost some nodes')
  return positions
}

export function layoutRoute(model: RouteModel): Promise<Positions> {
  return layoutGraph(
    model.nodes.map((node) => ({ id: node.id, width: NODE_WIDTH, height: NODE_HEIGHT })),
    model.edges.map((edge) => ({ from: edge.from_step_id, to: edge.to_step_id })),
  )
}
