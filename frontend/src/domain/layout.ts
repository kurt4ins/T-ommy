import type { RouteModel } from './graph'

export const NODE_WIDTH = 280
export const NODE_HEIGHT = 176

export type Positions = Record<string, { x: number; y: number }>

/**
 * Computes node positions with ELK (layered, left to right). The server never sends coordinates.
 * Rejects when the layout cannot be computed: the caller then shows the list.
 * ELK is loaded on demand: it is large and the list view does not need it.
 */
export async function layoutRoute(model: RouteModel): Promise<Positions> {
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
    children: model.nodes.map((node) => ({ id: node.id, width: NODE_WIDTH, height: NODE_HEIGHT })),
    edges: model.edges.map((edge, index) => ({
      id: `edge-${index}`,
      sources: [edge.from_step_id],
      targets: [edge.to_step_id],
    })),
  })
  const positions: Positions = {}
  for (const child of graph.children ?? []) {
    if (child.x === undefined || child.y === undefined) throw new Error(`No position for step ${child.id}`)
    positions[child.id] = { x: child.x, y: child.y }
  }
  if (Object.keys(positions).length !== model.nodes.length) throw new Error('Layout lost some steps')
  return positions
}
