import React from 'react';
import { ConfirmationDialog } from '../common/ConfirmationDialog';

export const DeleteConfirmDialog = ({
  isOpen,
  onClose,
  onConfirm,
  itemType = 'records',
  details = '',
  isLoading = false,
}) => {
  return (
    <ConfirmationDialog
      isOpen={isOpen}
      onClose={onClose}
      onConfirm={onConfirm}
      title={`Delete ${itemType}?`}
      description={`Are you sure you want to delete ${itemType}? ${details} This action cannot be reversed.`}
      confirmText="Permanently Delete"
      cancelText="Cancel"
      isDanger={true}
      isLoading={isLoading}
    />
  );
};
