import 'package:flutter/material.dart';

import '../api.dart';

const _plum = Color(0xff41245c);
const _canvas = Color(0xfffaf9f7);

/// Guided first-login onboarding or profile editor for students.
class StudentProfileFormScreen extends StatefulWidget {
  const StudentProfileFormScreen({
    super.key,
    required this.api,
    required this.initial,
    this.isOnboarding = false,
  });

  final Api api;
  final Map<String, dynamic> initial;
  final bool isOnboarding;

  @override
  State<StudentProfileFormScreen> createState() =>
      _StudentProfileFormScreenState();
}

class _StudentProfileFormScreenState extends State<StudentProfileFormScreen> {
  final _form = GlobalKey<FormState>();
  late final TextEditingController _hostelId;
  late final TextEditingController _phone;
  late final TextEditingController _personalEmail;
  late final TextEditingController _dob;
  late final TextEditingController _department;
  late final TextEditingController _branch;
  late final TextEditingController _section;
  late final TextEditingController _parentName;
  late final TextEditingController _parentPhone;
  String? _year;
  bool _saving = false;
  String? _error;

  static const _years = [
    '1st Year',
    '2nd Year',
    '3rd Year',
    '4th Year',
    'PG 1st Year',
    'PG 2nd Year',
  ];

  @override
  void initState() {
    super.initState();
    final p = widget.initial;
    final s = Map<String, dynamic>.from(p['student'] ?? p);
    _hostelId = TextEditingController(text: '${s['hostel_member_id'] ?? ''}');
    _phone = TextEditingController(text: '${p['phone'] ?? ''}');
    _personalEmail = TextEditingController(text: '${s['personal_email'] ?? ''}');
    _dob = TextEditingController(text: '${s['date_of_birth'] ?? ''}');
    _department = TextEditingController(text: '${s['department'] ?? ''}');
    _branch = TextEditingController(text: '${s['branch'] ?? ''}');
    _section = TextEditingController(text: '${s['section'] ?? ''}');
    _parentName = TextEditingController(text: '${s['parent_name'] ?? ''}');
    _parentPhone = TextEditingController(text: '${s['parent_phone'] ?? ''}');
    final initialYear = '${s['academic_year'] ?? ''}'.trim();
    _year = _years.contains(initialYear) ? initialYear : null;
  }

  @override
  void dispose() {
    for (final c in [
      _hostelId,
      _phone,
      _personalEmail,
      _dob,
      _department,
      _branch,
      _section,
      _parentName,
      _parentPhone,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _pickDob() async {
    final current = DateTime.tryParse(_dob.text.trim()) ?? DateTime(2005, 1, 1);
    final picked = await showDatePicker(
      context: context,
      initialDate: current,
      firstDate: DateTime(1990),
      lastDate: DateTime.now(),
    );
    if (picked != null) {
      _dob.text =
          '${picked.year.toString().padLeft(4, '0')}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    }
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.api.patch('/students/me/profile', {
        'hostel_member_id': _hostelId.text.trim().toUpperCase(),
        'phone': _phone.text.trim(),
        'personal_email': _personalEmail.text.trim().isEmpty
            ? null
            : _personalEmail.text.trim(),
        'date_of_birth': _dob.text.trim(),
        'academic_year': _year,
        'department': _department.text.trim(),
        'branch': _branch.text.trim(),
        'section': _section.text.trim(),
        'parent_name': _parentName.text.trim(),
        'parent_phone': _parentPhone.text.trim(),
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  InputDecoration _dec(String label, IconData icon, {String? hint}) =>
      InputDecoration(
        labelText: label,
        hintText: hint,
        prefixIcon: Icon(icon, size: 20, color: _plum),
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: Color(0xffe2dbe6)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: Color(0xffe2dbe6)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: _plum, width: 1.6),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _canvas,
      appBar: AppBar(
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.transparent,
        title: Text(
          widget.isOnboarding ? 'Complete Your Profile' : 'Edit Profile',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
      ),
      body: Form(
        key: _form,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(18, 16, 18, 36),
          children: [
            if (widget.isOnboarding)
              Container(
                padding: const EdgeInsets.all(14),
                margin: const EdgeInsets.only(bottom: 16),
                decoration: BoxDecoration(
                  color: const Color(0xffefe6f5),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: const Row(
                  children: [
                    Icon(Icons.badge_outlined, color: _plum),
                    SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        'Please fill in your Hostel ID, academic, and parent details to finish setting up your account.',
                        style: TextStyle(fontSize: 13, color: _plum),
                      ),
                    ),
                  ],
                ),
              ),
            const _SectionLabel('Hostel & Identity'),
            TextFormField(
              controller: _hostelId,
              textCapitalization: TextCapitalization.characters,
              decoration: _dec('Hostel ID (Primary ID)', Icons.badge_outlined,
                  hint: 'e.g. GGU-BH1-0042'),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? 'Enter your Hostel ID' : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _phone,
              keyboardType: TextInputType.phone,
              decoration: _dec('Mobile number', Icons.phone_outlined),
              validator: (v) => (v == null || v.trim().length < 10)
                  ? 'Enter a valid mobile number'
                  : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _personalEmail,
              keyboardType: TextInputType.emailAddress,
              decoration: _dec(
                  'Personal email (optional)', Icons.alternate_email_outlined),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _dob,
              readOnly: true,
              onTap: _pickDob,
              decoration: _dec('Date of birth (YYYY-MM-DD)',
                  Icons.cake_outlined),
              validator: (v) => (v == null || v.trim().isEmpty)
                  ? 'Select your date of birth'
                  : null,
            ),
            const SizedBox(height: 20),
            const _SectionLabel('Academic Details'),
            DropdownButtonFormField<String>(
              initialValue: _year,
              decoration: _dec('Year', Icons.school_outlined),
              items: _years
                  .map((y) => DropdownMenuItem(value: y, child: Text(y)))
                  .toList(),
              onChanged: (v) => setState(() => _year = v),
              validator: (v) => v == null ? 'Select your academic year' : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _department,
              decoration: _dec('Department', Icons.account_balance_outlined,
                  hint: 'e.g. Engineering'),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? 'Enter department' : null,
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextFormField(
                    controller: _branch,
                    decoration:
                        _dec('Branch', Icons.code_outlined, hint: 'e.g. CSE'),
                    validator: (v) =>
                        (v == null || v.trim().isEmpty) ? 'Enter branch' : null,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: TextFormField(
                    controller: _section,
                    textCapitalization: TextCapitalization.characters,
                    decoration: _dec('Section', Icons.groups_outlined,
                        hint: 'e.g. A'),
                    validator: (v) => (v == null || v.trim().isEmpty)
                        ? 'Enter section'
                        : null,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            const _SectionLabel('Parent / Guardian Details'),
            TextFormField(
              controller: _parentName,
              decoration: _dec('Parent / Guardian name', Icons.family_restroom),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? 'Enter parent name' : null,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _parentPhone,
              keyboardType: TextInputType.phone,
              decoration: _dec('Parent mobile number', Icons.call_outlined),
              validator: (v) => (v == null || v.trim().length < 10)
                  ? 'Enter valid parent phone'
                  : null,
            ),
            if (_error != null) ...[
              const SizedBox(height: 14),
              Text(_error!, style: const TextStyle(color: Colors.red)),
            ],
            const SizedBox(height: 24),
            FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: _plum,
                minimumSize: const Size.fromHeight(52),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                ),
              ),
              onPressed: _saving ? null : _save,
              child: _saving
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white),
                    )
                  : const Text(
                      'Save Profile',
                      style:
                          TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
                    ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10, left: 2),
      child: Text(
        text.toUpperCase(),
        style: const TextStyle(
          fontSize: 11.5,
          letterSpacing: 0.9,
          fontWeight: FontWeight.w700,
          color: Color(0xff6b5c78),
        ),
      ),
    );
  }
}
