import '@xyflow/react/dist/style.css'

import { Background, BackgroundVariant, Controls, type Edge, Handle, MarkerType, MiniMap, type Node, type NodeProps, Position, ReactFlow, useNodesState } from '@xyflow/react'
import { Check } from 'lucide-react'
import { useEffect, useMemo } from 'react'

import { formatHours, plural } from '../../domain/format'
import type { RouteModel, RouteNode } from '../../domain/graph'
import { layoutGraph, layoutRoute, MINI_HEIGHT, MINI_WIDTH, SUMMARY_HEIGHT, SUMMARY_WIDTH } from '../../domain/layout'
import type { SummaryGraph, SummaryNode } from '../../domain/levels'
import { Spinner } from '../../ui'
import { StepSummary } from './StepSummary'

type StepFlowNode = Node<{ node: RouteNode }, 'step'>
type SummaryFlowNode = Node<{ node: SummaryNode }, 'summary'>
type MiniFlowNode = Node<{ node: SummaryNode }, 'mini'>
type FlowNode = StepFlowNode | SummaryFlowNode | MiniFlowNode

function StepNode({ data, selected }: NodeProps<StepFlowNode>) {
  const { node } = data
  return (
    <div className={`step-node is-${node.step.status}${node.shared ? ' is-shared' : ''}${node.step.status === 'not_needed' ? ' is-muted' : ''}${selected ? ' is-selected' : ''}`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <StepSummary node={node} />
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  )
}

/** A card of the directions and stages views, as the prototype draws it: what it is, the title, progress and time left. */
function SummaryCard({ data, selected }: NodeProps<SummaryFlowNode>) {
  const { node } = data
  const percent = node.total ? Math.round((node.done / node.total) * 100) : 0
  const finished = node.total > 0 && node.done === node.total
  return (
    <div className={`rf-card rf-${node.role}${finished ? ' rf-done' : ''}${selected ? ' rf-selected' : ''}`} style={{ width: SUMMARY_WIDTH, height: SUMMARY_HEIGHT }}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="rf-card-head">
        <span>{node.head}</span>
        {finished ? (
          <span className="rf-status-done">
            <Check size={12} aria-hidden /> Выполнено
          </span>
        ) : (
          <span>
            {node.done} из {node.total}
          </span>
        )}
      </div>
      <div className="rf-card-title">{node.title}</div>
      <div className="rf-progress" aria-hidden>
        <i style={{ width: `${percent}%` }} />
      </div>
      <div className="rf-card-foot">
        {node.total} {plural(node.total, 'шаг', 'шага', 'шагов')}
        {node.hoursLeft > 0 ? ` · осталось ${formatHours(node.hoursLeft)}` : ''}
      </div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  )
}

/** A stage on the home page: what it is, the title and progress, nothing else. */
function MiniCard({ data }: NodeProps<MiniFlowNode>) {
  const { node } = data
  const percent = node.total ? Math.round((node.done / node.total) * 100) : 0
  return (
    <div className={`rf-mini${node.total > 0 && node.done === node.total ? ' rf-done' : ''}`} style={{ width: MINI_WIDTH, height: MINI_HEIGHT }}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="rf-card-head">
        <span>{node.head}</span>
        <span>
          {node.done} из {node.total}
        </span>
      </div>
      <div className="rf-card-title">{node.title}</div>
      <div className="rf-progress" aria-hidden>
        <i style={{ width: `${percent}%` }} />
      </div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  )
}

const nodeTypes = { step: StepNode, summary: SummaryCard, mini: MiniCard }

interface Props {
  /** The steps view draws `model`; the other two draw `summary`. */
  model: RouteModel
  summary?: SummaryGraph | null
  onSelect: (id: string) => void
  /** Called when positions cannot be computed: the screen switches to the list. */
  onLayoutError: () => void
  /** A still picture for the home page: no dragging, zoom, controls or clicks on cards. */
  preview?: boolean
}

const required = { stroke: 'var(--nav-control-border)', strokeWidth: 1.5 }
const membership = { stroke: 'var(--nav-control-border)', strokeWidth: 1.5, strokeDasharray: '2 5' }

/**
 * The route as a graph. Positions are computed here (ELK); the server sends only the meaning.
 * Dragging moves a card on the screen and nothing else: connections cannot be drawn or removed,
 * the plan changes only through a proposal the person confirms.
 */
export function RouteGraph({ model, summary = null, onSelect, onLayoutError, preview = false }: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>([])
  // Layout depends on the shape only: a status change must not throw dragged cards back.
  const shape = summary
    ? JSON.stringify([summary.nodes.map((node) => node.id), summary.edges.map((edge) => [edge.from, edge.to])])
    : JSON.stringify([model.nodes.map((node) => node.id), model.edges.map((edge) => [edge.from_step_id, edge.to_step_id])])

  useEffect(() => {
    let cancelled = false
    const positions = summary
      ? layoutGraph(
          summary.nodes.map((node) => ({ id: node.id, width: preview ? MINI_WIDTH : SUMMARY_WIDTH, height: preview ? MINI_HEIGHT : SUMMARY_HEIGHT })),
          summary.edges,
        )
      : layoutRoute(model)
    positions
      .then((at) => {
        if (cancelled) return
        setNodes(
          summary
            ? summary.nodes.map((node) => ({ id: node.id, type: preview ? ('mini' as const) : ('summary' as const), position: at[node.id]!, data: { node } }))
            : model.nodes.map((node) => ({ id: node.id, type: 'step' as const, position: at[node.id]!, data: { node } })),
        )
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
    if (summary) {
      const byId = new Map(summary.nodes.map((node) => [node.id, node]))
      setNodes((current) => current.map((node) => (node.type !== 'step' && byId.has(node.id) ? { ...node, data: { node: byId.get(node.id)! } } : node)))
    } else {
      const byId = new Map(model.nodes.map((node) => [node.id, node]))
      setNodes((current) => current.map((node) => (node.type === 'step' && byId.has(node.id) ? { ...node, data: { node: byId.get(node.id)! } } : node)))
    }
  }, [model, summary, setNodes])

  const edges: Edge[] = useMemo(
    () =>
      summary
        ? summary.edges.map((edge) => ({
            id: `${edge.from}>${edge.to}`,
            source: edge.from,
            target: edge.to,
            type: 'smoothstep',
            style: edge.kind === 'membership' ? membership : required,
            markerEnd: edge.kind === 'required' ? { type: MarkerType.ArrowClosed } : undefined,
            focusable: false,
            deletable: false,
          }))
        : model.edges.map((edge) => ({
            id: `${edge.from_step_id}>${edge.to_step_id}`,
            source: edge.from_step_id,
            target: edge.to_step_id,
            type: 'smoothstep',
            style: required,
            markerEnd: { type: MarkerType.ArrowClosed },
            focusable: false,
            deletable: false,
          })),
    [model.edges, summary],
  )

  const expected = summary ? summary.nodes.length : model.nodes.length
  if (nodes.length === 0 && expected > 0) return <Spinner label="Раскладываем граф" />
  if (preview) {
    return (
      <div className="rf-host rf-preview" data-testid="route-preview">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          nodesDraggable={false}
          nodesConnectable={false}
          nodesFocusable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          panOnDrag={false}
          zoomOnScroll={false}
          zoomOnPinch={false}
          zoomOnDoubleClick={false}
          preventScrolling={false}
          deleteKeyCode={null}
          fitView
          fitViewOptions={{ padding: 0.2, maxZoom: 1.1 }}
          minZoom={0.1}
          maxZoom={1.1}
          proOptions={{ hideAttribution: true }}
          aria-hidden
        />
      </div>
    )
  }
  return (
    <div className="rf-host" data-testid="route-graph">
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
