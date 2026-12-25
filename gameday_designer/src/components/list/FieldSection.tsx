/**
 * FieldSection Component
 *
 * Displays a collapsible field container with nested stage sections.
 */

import React, { useState, useCallback, memo, useMemo } from 'react';
import { Card, Button } from 'react-bootstrap';
import { useTypedTranslation } from '../../i18n/useTypedTranslation';
import StageSection from './StageSection';
import type { FieldNode, StageNode } from '../../types/flowchart';
import {
  useDesignerActions as useDesignerEditActions,
  useDesignerSelection,
  useDesignerView,
} from './context/DesignerListContext';
import { ICONS } from '../../utils/iconConstants';
import './FieldSection.css';

export interface FieldSectionProps {
  field: FieldNode;
  stages: StageNode[];
  isExpanded: boolean;
}

interface FieldNameEditorProps {
  name: string;
  isEditing: boolean;
  editedName: string;
  readOnly: boolean;
  onEditedNameChange: (value: string) => void;
  onSave: () => void;
  onStartEdit: (e: React.MouseEvent) => void;
  onKeyDown: (e: React.KeyboardEvent) => void;
  t: import('i18next').TFunction;
}

/**
 * The name / inline-edit region of the field header. Extracted so the parent
 * callback stays small; behavior is identical to the previous inline JSX.
 */
const FieldNameEditor: React.FC<FieldNameEditorProps> = ({
  name,
  isEditing,
  editedName,
  readOnly,
  onEditedNameChange,
  onSave,
  onStartEdit,
  onKeyDown,
  t,
}) => {
  if (isEditing) {
    return (
      <input
        type="text"
        className="form-control form-control-sm me-2 me-auto"
        value={editedName}
        onChange={(e) => onEditedNameChange(e.target.value)}
        onBlur={onSave}
        onKeyDown={onKeyDown}
        onClick={(e) => e.stopPropagation()}
        autoFocus
        style={{ maxWidth: '200px' }}
      />
    );
  }

  return (
    <>
      <strong className="me-2">{name}</strong>
      {!readOnly && (
        <Button
          size="sm"
          variant="link"
          onClick={onStartEdit}
          aria-label={t('ui:tooltip.editFieldName')}
          className="p-0 me-auto btn-adaptive"
          style={{ fontSize: '0.875rem' }}
          title={t('ui:tooltip.editFieldName')}
        >
          <i className={`bi ${ICONS.PENCIL_SMALL}`}></i>
          <span className="btn-label-adaptive">{t('ui:button.edit')}</span>
        </Button>
      )}
      {readOnly && <span className="me-auto" />}
    </>
  );
};

/**
 * The shared canvas values (nodes, selection, editing callbacks, view flags)
 * come from ``DesignerListProvider``; only the field shown and its stages and
 * expansion are props.
 */
const FieldSection: React.FC<FieldSectionProps> = memo(({
  field,
  stages,
  isExpanded: isExpandedProp,
}) => {
  const { highlightedElement, onSelectNode, selectedNodeId } = useDesignerSelection();
  const { onUpdate, onDelete, onAddStage } = useDesignerEditActions();
  const { expandedStageIds = new Set<string>(), readOnly = false } = useDesignerView();
  const { t } = useTypedTranslation(['ui']);
  const [isEditingName, setIsEditingName] = useState(false);
  const [editedName, setEditedName] = useState(field.data.name);
  const [localExpanded, setLocalExpanded] = useState(true);
  
  // Combine local state with prop (if prop is true, it overrides local state)
  const isExpanded = isExpandedProp || localExpanded;

  const sortedStages = useMemo(() => 
    [...stages].sort((a, b) => a.data.order - b.data.order),
    [stages]
  );

  const isSelected = selectedNodeId === field.id;
  const isHighlighted = highlightedElement?.id === field.id && highlightedElement?.type === 'field';

  const handleToggleExpand = useCallback(() => {
    setLocalExpanded((prev) => !prev);
  }, []);

  const handleAddStage = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      onAddStage(field.id);
    },
    [field.id, onAddStage]
  );

  const handleDelete = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      onDelete(field.id);
    },
    [field.id, onDelete]
  );

  const handleStartEdit = useCallback((e: React.MouseEvent) => {
    e.stopPropagation();
    setIsEditingName(true);
    setEditedName(field.data.name);
  }, [field.data.name]);

  const handleSaveName = useCallback(() => {
    setIsEditingName(false);
    if (editedName.trim() !== '' && editedName !== field.data.name) {
      onUpdate(field.id, { name: editedName.trim() });
    } else {
      setEditedName(field.data.name);
    }
  }, [editedName, field.id, field.data.name, onUpdate]);

  const handleNameKeyPress = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === 'Enter') {
        handleSaveName();
      } else if (e.key === 'Escape') {
        setIsEditingName(false);
        setEditedName(field.data.name);
      }
    },
    [handleSaveName, field.data.name]
  );

  const handleSelectField = useCallback(() => {
    onSelectNode(field.id);
  }, [field.id, onSelectNode]);

  const handleColorChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    e.stopPropagation();
    onUpdate(field.id, { color: e.target.value });
  }, [field.id, onUpdate]);

  return (
    <Card
      id={`field-${field.id}`}
      className={`field-section mb-3 ${isSelected ? 'selected' : ''} ${isHighlighted ? 'element-highlighted' : ''}`}
      onClick={handleSelectField}
    >
      <Card.Header
        className="field-section__header d-flex align-items-center"
        onClick={handleToggleExpand}
        style={{
          cursor: 'pointer',
          borderLeft: `4px solid ${field.data.color || 'var(--bs-primary)'}`,
        }}
      >
        <i className={`bi ${isExpanded ? ICONS.EXPANDED : ICONS.COLLAPSED} me-2`}></i>

        <FieldNameEditor
          name={field.data.name}
          isEditing={isEditingName}
          editedName={editedName}
          readOnly={readOnly}
          onEditedNameChange={setEditedName}
          onSave={handleSaveName}
          onStartEdit={handleStartEdit}
          onKeyDown={handleNameKeyPress}
          t={t}
        />

        {!readOnly && (
          <button
            className="btn btn-sm btn-outline-primary btn-adaptive me-2"
            onClick={handleAddStage}
            aria-label={t('ui:button.addStage')}
            title={t('ui:tooltip.addStage')}
            data-testid="add-stage-button"
          >
            <i className={`bi ${ICONS.ADD} me-2`}></i>
            <span className="btn-label-adaptive">{t('ui:button.addStage')}</span>
          </button>
        )}

        <input
          type="color"
          value={field.data.color || '#d1ecf1'}
          onChange={handleColorChange}
          onClick={(e) => e.stopPropagation()}
          title={t('ui:tooltip.fieldColor')}
          className="me-2"
          style={{ width: '28px', height: '28px', border: 'none', borderRadius: '50%', cursor: 'pointer' }}
          disabled={readOnly}
        />

        {!readOnly && (
          <Button 
            variant="outline-danger" 
            size="sm" 
            onClick={handleDelete} 
            aria-label={t('ui:tooltip.deleteField')}
            className="btn-adaptive"
            title={t('ui:tooltip.deleteField')}
          >
            <i className={`bi ${ICONS.DELETE}`}></i>
          </Button>
        )}
      </Card.Header>

      {isExpanded && (
        <Card.Body className="field-section__body">
          {sortedStages.length === 0 ? (
            <div className="text-center py-4">
              <i className={`bi ${ICONS.STAGE} me-2`} style={{ fontSize: '2rem', opacity: 0.3 }}></i>
              <p className="text-muted mb-3">{t('ui:message.noStagesYet')}</p>
              {!readOnly && (
                <button 
                  className="btn btn-outline-primary btn-adaptive px-4"
                  onClick={handleAddStage} 
                  aria-label={t('ui:button.addStage')} 
                  title={t('ui:tooltip.addStage')}
                >
                  <i className={`bi ${ICONS.ADD} me-2`}></i>
                  <span className="btn-label-adaptive">{t('ui:button.addStage')}</span>
                </button>
              )}
            </div>
          ) : (
            <>
              {sortedStages.map((stage) => (
                <StageSection
                  key={stage.id}
                  stage={stage}
                isExpanded={expandedStageIds?.has?.(stage.id)}
                />
              ))}
            </>
          )}
        </Card.Body>
      )}
    </Card>
  );
});

export default FieldSection;
