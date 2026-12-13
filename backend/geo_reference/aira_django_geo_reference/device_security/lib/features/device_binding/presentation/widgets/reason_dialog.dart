import 'package:flutter/material.dart';

/// Reason for an administrator action. Validation: [minLength]..300 characters after trimming.
/// Returns the trimmed reason, or null when cancelled.
Future<String?> showReasonDialog(
  BuildContext context, {
  required String title,
  required String message,
  required String confirmLabel,
  String fieldLabel = 'Reason',
  int minLength = 3,
  int maxLength = 300,
  bool optional = false,
}) => showDialog<String>(
  context: context,
  builder: (_) => _ReasonDialog(
    title: title,
    message: message,
    confirmLabel: confirmLabel,
    fieldLabel: fieldLabel,
    minLength: minLength,
    maxLength: maxLength,
    optional: optional,
  ),
);

class _ReasonDialog extends StatefulWidget {
  const _ReasonDialog({
    required this.title,
    required this.message,
    required this.confirmLabel,
    required this.fieldLabel,
    required this.minLength,
    required this.maxLength,
    required this.optional,
  });
  final String title, message, confirmLabel, fieldLabel;
  final int minLength, maxLength;
  final bool optional;

  @override
  State<_ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<_ReasonDialog> {
  final _controller = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final v = _controller.text.trim();
    if (!(widget.optional && v.isEmpty) && v.length < widget.minLength) {
      setState(() => _error = 'Enter at least ${widget.minLength} characters.');
      return;
    }
    Navigator.of(context).pop(v);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(widget.message),
          const SizedBox(height: 12),
          TextField(
            key: const Key('reason_field'),
            controller: _controller,
            maxLength: widget.maxLength,
            maxLines: 3,
            minLines: 2,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              labelText: widget.fieldLabel,
              errorText: _error,
              errorMaxLines: 2,
            ),
            onChanged: (_) {
              if (_error != null) setState(() => _error = null);
            },
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        key: const Key('reason_cancel'),
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        key: const Key('reason_confirm'),
        onPressed: _submit,
        child: Text(widget.confirmLabel),
      ),
    ],
  );
}
