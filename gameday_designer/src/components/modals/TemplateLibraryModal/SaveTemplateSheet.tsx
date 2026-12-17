import React, { useState } from 'react';
import { Modal, Button, Form } from 'react-bootstrap';
import type { DesignerPermissions } from '../../../api/designerApiTypes';
import { useTypedTranslation } from '../../../i18n/useTypedTranslation';

interface SaveTemplateSheetProps {
  show: boolean;
  onHide: () => void;
  onSave: (data: { name: string; description: string; sharing: 'PRIVATE' | 'ASSOCIATION' | 'GLOBAL' }) => void;
  permissions: DesignerPermissions;
}

const SaveTemplateSheet: React.FC<SaveTemplateSheetProps> = ({ show, onHide, onSave, permissions }) => {
  const { t } = useTypedTranslation(['ui']);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [sharing, setSharing] = useState<'PRIVATE' | 'ASSOCIATION' | 'GLOBAL'>('PRIVATE');
  const [validated, setValidated] = useState(false);

  const scopeOptions = [
    { value: 'PRIVATE' as const, icon: <i className="bi bi-lock me-1"></i>, label: t('ui:saveTemplate.scopePersonal'), desc: t('ui:saveTemplate.scopePersonalDesc') },
    { value: 'ASSOCIATION' as const, icon: <i className="bi bi-bank me-1"></i>, label: t('ui:saveTemplate.scopeAssociation'), desc: t('ui:saveTemplate.scopeAssociationDesc') },
    { value: 'GLOBAL' as const, icon: <i className="bi bi-globe me-1"></i>, label: t('ui:saveTemplate.scopeGlobal'), desc: t('ui:saveTemplate.scopeGlobalDesc') },
  ];

  // Every user may own PRIVATE templates; ASSOCIATION needs template.share and
  // GLOBAL template.share_global (R3-8, D39). The guard only hides options
  // (R60) — the server decides the save on the template's sharing level.
  const allowed = {
    PRIVATE: true,
    ASSOCIATION: permissions['template.share'],
    GLOBAL: permissions['template.share_global'],
  };
  const visibleScopeOptions = scopeOptions.filter(opt => allowed[opt.value]);

  const handleSave = () => {
    setValidated(true);
    if (!name.trim()) return;
    onSave({ name: name.trim(), description, sharing });
    setName(''); setDescription(''); setSharing('PRIVATE'); setValidated(false);
  };

  return (
    <Modal
      show={show}
      onHide={onHide}
      centered
      backdropClassName="template-save-backdrop"
      className="template-save-modal"
    >
      <Modal.Header closeButton>
        <Modal.Title><i className="bi bi-download me-2"></i>{t('ui:saveTemplate.title')}</Modal.Title>
      </Modal.Header>
      <Modal.Body>
        <Form noValidate>
          <Form.Group className="mb-3">
            <Form.Label className="fw-semibold small text-uppercase">{t('ui:saveTemplate.nameLabel')}</Form.Label>
            <Form.Control
              placeholder={t('ui:saveTemplate.namePlaceholder')}
              value={name}
              onChange={e => setName(e.target.value)}
              isInvalid={validated && !name.trim()}
            />
            <Form.Control.Feedback type="invalid">{t('ui:saveTemplate.nameRequired')}</Form.Control.Feedback>
          </Form.Group>

          <Form.Group className="mb-3">
            <Form.Label className="fw-semibold small text-uppercase">{t('ui:saveTemplate.descriptionLabel')}</Form.Label>
            <Form.Control
              as="textarea"
              rows={2}
              placeholder={t('ui:saveTemplate.descriptionPlaceholder')}
              value={description}
              onChange={e => setDescription(e.target.value)}
            />
          </Form.Group>

          <Form.Group>
            <Form.Label className="fw-semibold small text-uppercase">{t('ui:saveTemplate.visibilityLabel')}</Form.Label>
            <div className="d-flex gap-2">
              {visibleScopeOptions.map(opt => (
                <div
                  key={opt.value}
                  className={`flex-fill border rounded p-2 text-center ${sharing === opt.value ? 'border-primary bg-primary bg-opacity-10' : ''}`}
                  style={{ cursor: 'pointer' }}
                  data-testid={`sharing-option-${opt.value.toLowerCase()}`}
                  onClick={() => setSharing(opt.value)}
                >
                  <div style={{ fontSize: 22 }}>{opt.icon}</div>
                  <div className="fw-semibold small">{opt.label}</div>
                  <div className="text-muted" style={{ fontSize: 11 }}>{opt.desc}</div>
                </div>
              ))}
            </div>
          </Form.Group>
        </Form>
      </Modal.Body>
      <Modal.Footer>
        <Button variant="outline-secondary" onClick={onHide}>{t('ui:saveTemplate.cancel')}</Button>
        <Button variant="success" onClick={handleSave}>{t('ui:saveTemplate.save')}</Button>
      </Modal.Footer>
    </Modal>
  );
};

export default SaveTemplateSheet;
