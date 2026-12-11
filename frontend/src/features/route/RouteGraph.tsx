import '@xyflow/react/dist/style.css'

import { Background, BackgroundVariant, Controls, Handle, MiniMap, MarkerType, type Node, type NodeProps, Position, ReactFlow, useNodesState } from '@xyflow/react'
import { useEffect, useMemo } from 'react'

import type { RouteModel, RouteNode } from '../../domain/graph'
import { layoutRoute } from '../../domain/layout'
import { Spinner } from '../../ui'
import { StepSummary } from './StepSummary'

type StepFlowNode = Node<{ node: RouteNode }, 'step'>

function StepNode({ data }: NodeProps<StepFlowNode>) {
  const { node } = data
  return (
    <div className={`step-node is-${node.step.status}${node.shared ? ' is-shared' : ''}${node.step.status === 'not_needed' ? ' is-muted' : ''}`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <StepSummary node={node} />
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  )
}

const nodeTypes = { step: StepNode }

interface Props {
  model: RouteModel
  onSelect: (stepId: string) => void
  /** Called when positions cannot be computed: the screen switches to the list. */
  onLayoutError: () => void
}

/**
 * The route as a graph. Positions are computed here (ELK); the server sends only the meaning.
 * Dragging moves a card on the screen and nothing else: connections cannot be drawn or removed,
 * the plan changes only through a proposal the person confirms.
 */
export function RouteGraph({ model, onSelect, onLayoutError }: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<StepFlowNode>([])
  // Layout depends on the shape only: a status change must not throw dragged cards back.
  const shape = JSON.stringify([model.nodes.map((node) => node.id), model.edges.map((edge) => [edge.from_step_id, edge.to_step_id])])

  useEffect(() => {
    let cancelled = false
    layoutRoute(model)
      .then((positions) => {
        if (cancelled) return
        setNodes(model.nodes.map((node) => ({ id: node.id, type: 'step', position: positions[node.id]!, data: { node } })))
      })
      .catch(() => {
        if (!cancelled) onLayoutError()
      })
    return () => {
      cancelled = true
    }
    // oxlint-disable-next-line react/exhaustive-deps -- see the comment on `shape`
  }, [shape])

  useEffect(() => {
    const byId = new Map(model.nodes.map((node) => [node.id, node]))
    setNodes((current) => current.map((node) => ({ ...node, data: { node: byId.get(node.id) ?? node.data.node } })))
  }, [model, setNodes])

  const edges = useMemo(
    () =>
      model.edges.map((edge) => ({
        id: `${edge.from_step_id}>${edge.to_step_id}`,
        source: edge.from_step_id,
        target: edge.to_step_id,
        type: 'smoothstep',
        markerEnd: { type: MarkerType.ArrowClosed },
        focusable: false,
        deletable: false,
      })),
    [model.edges],
  )

  if (nodes.length === 0 && model.nodes.length > 0) return <Spinner label="Раскладываем граф" />
  return (
    <div className="route-canvas" data-testid="route-graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onNodeClick={(_, node) => onSelect(node.id)}
        nodesConnectable={false}
        edgesReconnectable={false}
        deleteKeyCode={null}
        fitView
        minZoom={0.25}
        aria-label="Граф маршрута"
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1.5} />
        <Controls showInteractive={false} />
        <MiniMap pannable zoomable ariaLabel="Карта маршрута" />
      </ReactFlow>
    </div>
  )
}
