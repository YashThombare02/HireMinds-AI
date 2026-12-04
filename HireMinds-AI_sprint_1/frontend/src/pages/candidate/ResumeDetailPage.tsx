import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Alert } from '../../components/ui/Alert';
import { Modal } from '../../components/ui/Modal';
import { Input } from '../../components/ui/Input';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { resumeService } from '../../services/resumeService';
import { reportService } from '../../services/reportService';
import { ResumeDiagnosticReport } from '../../types';
import type { ResumeCorrection, ResumeDetail } from '../../types/resume';
import { ParsedSections } from '../../components/resume/ParsedSections';
import { SuggestionsPanel } from '../../components/resume/SuggestionsPanel';
import {
  FileText,
  CheckCircle2,
  Edit3,
  Sparkles,
  ArrowLeft,
  Plus,
  X,
  ShieldCheck,
  AlertTriangle,
} from 'lucide-react';
import { getErrorMessage } from '../../services/api';

export const ResumeDetailPage: React.FC = () => {
  const { resumeId } = useParams<{ resumeId: string }>();
  const navigate = useNavigate();

  const [resume, setResume] = useState<ResumeDetail | null>(null);
  const [diagnostic, setDiagnostic] = useState<ResumeDiagnosticReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Edit Skills Modal State
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [skillsList, setSkillsList] = useState<string[]>([]);
  const [newSkillInput, setNewSkillInput] = useState('');
  const [savingSkills, setSavingSkills] = useState(false);
  // Bumped after every successful save so the suggestions panel refetches.
  const [suggestionsKey, setSuggestionsKey] = useState(0);

  const fetchResumeData = async () => {
    if (!resumeId) return;
    setLoading(true);
    try {
      const id = parseInt(resumeId, 10);
      const [resumeData, diagnosticData] = await Promise.all([
        resumeService.getResume(id),
        reportService.getResumeDiagnostic(id),
      ]);
      setResume(resumeData);
      setDiagnostic(diagnosticData);
      // Initialize skills for editor
      const activeSkills = resumeData.is_reviewed_by_candidate
        ? resumeData.candidate_corrected_data?.skills || resumeData.extracted_skills
        : resumeData.extracted_skills;
      setSkillsList(activeSkills || []);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchResumeData();
  }, [resumeId]);

  const handleAddSkill = () => {
    const trimmed = newSkillInput.trim();
    if (trimmed && !skillsList.some((s) => s.toLowerCase() === trimmed.toLowerCase())) {
      setSkillsList([...skillsList, trimmed]);
      setNewSkillInput('');
    }
  };

  const handleRemoveSkill = (skillToRemove: string) => {
    setSkillsList(skillsList.filter((s) => s !== skillToRemove));
  };

  const handleSaveVerifiedSkills = async () => {
    if (!resume) return;
    setSavingSkills(true);
    setError(null);
    try {
      // The backend replaces candidate_corrected_data wholesale, so carry over
      // any section corrections the candidate already saved.
      const saved = resume.candidate_corrected_data;
      const payload: ResumeCorrection = { skills: skillsList };
      if (saved?.education) payload.education = saved.education;
      if (saved?.projects) payload.projects = saved.projects;
      if (saved?.experience) payload.experience = saved.experience;
      const updated = await resumeService.reviewAndCorrect(resume.id, payload);
      setResume(updated);
      setSuggestionsKey((k) => k + 1);
      setIsEditModalOpen(false);
      setSuccessMsg('Resume skills updated and verified successfully! Your verification bonus is now active.');
      // Refresh diagnostic
      const updatedDiag = await reportService.getResumeDiagnostic(resume.id);
      setDiagnostic(updatedDiag);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSavingSkills(false);
    }
  };

  const handleSectionsSaved = (updated: ResumeDetail) => {
    setResume(updated);
    setSuggestionsKey((k) => k + 1);
    setSuccessMsg('Resume sections updated and verified successfully.');
    if (updated.id) {
      reportService.getResumeDiagnostic(updated.id).then(setDiagnostic).catch(() => undefined);
    }
  };

  if (loading) {
    return (
      <AppLayout>
        <LoadingSpinner fullPage label="Analyzing parsed resume content..." />
      </AppLayout>
    );
  }

  if (!resume) {
    return (
      <AppLayout>
        <Alert type="error">Resume not found or access denied.</Alert>
      </AppLayout>
    );
  }

  const currentSkills = resume.is_reviewed_by_candidate
    ? resume.candidate_corrected_data?.skills || resume.extracted_skills
    : resume.extracted_skills;

  return (
    <AppLayout>
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-6">
        <div>
          <button
            onClick={() => navigate('/candidate/resumes')}
            className="text-xs text-indigo-700 hover:text-indigo-700 font-medium flex items-center gap-1.5 mb-2 cursor-pointer"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Back to resumes
          </button>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-bold text-slate-950 truncate max-w-lg">
              {resume.filename}
            </h1>
            {resume.is_reviewed_by_candidate ? (
              <Badge variant="success">Verified by You</Badge>
            ) : (
              <Badge variant="warning">Auto-extracted (Unreviewed)</Badge>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="primary"
            size="sm"
            onClick={() => setIsEditModalOpen(true)}
            leftIcon={<Edit3 className="w-3.5 h-3.5" />}
          >
            Verify / Edit Skills
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => navigate(`/candidate/resumes/${resume.id}/jobs`)}
          >
            Jobs For You
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate('/candidate/jobs')}
          >
            Browse All Jobs
          </Button>
        </div>
      </div>

      {error && (
        <Alert type="error" className="mb-6" onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {successMsg && (
        <Alert type="success" className="mb-6" onClose={() => setSuccessMsg(null)}>
          {successMsg}
        </Alert>
      )}

      {/* Diagnostics Banner */}
      {diagnostic && (
        <div className="mb-6 p-4 rounded-xl border border-indigo-500/20 bg-indigo-100/20 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 rounded-xl bg-indigo-600/20 border border-indigo-500/30 flex flex-col items-center justify-center shrink-0">
              <span className="text-lg font-bold text-indigo-700">
                {diagnostic.completeness_score}
              </span>
              <span className="text-[9px] uppercase tracking-wider text-indigo-700 font-semibold">
                Score
              </span>
            </div>
            <div>
              <h4 className="text-sm font-semibold text-slate-950">
                Resume Completeness Diagnostic
              </h4>
              <p className="text-xs text-slate-600 mt-0.5">
                Word count: {diagnostic.word_count} • Skills detected:{' '}
                {diagnostic.extracted_skills.length} • Education credentials:{' '}
                {diagnostic.education_records_count}
              </p>
            </div>
          </div>

          {!resume.is_reviewed_by_candidate && (
            <div className="flex items-center gap-2 text-xs text-amber-700 bg-amber-500/10 border border-amber-500/20 px-3 py-1.5 rounded-lg">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-700" />
              <span>Verifying your skills adds +15% to your completeness rating.</span>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left 2 Cols: Extracted Skills & Sections */}
        <div className="lg:col-span-2 space-y-6">
          {/* Extracted Technical Skills */}
          <Card>
            <CardHeader
              title={
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-indigo-700" />
                  <span>Technical Skills</span>
                  <span className="text-xs text-slate-500 font-normal">
                    ({currentSkills?.length || 0})
                  </span>
                </div>
              }
              subtitle={
                resume.is_reviewed_by_candidate
                  ? 'Candidate-verified technical skills'
                  : 'Automatically extracted by NLP taxonomy pipeline'
              }
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setIsEditModalOpen(true)}
                  leftIcon={<Edit3 className="w-3.5 h-3.5" />}
                >
                  Edit
                </Button>
              }
            />

            {currentSkills?.length === 0 ? (
              <p className="text-xs text-slate-500 italic py-2">
                No technical skills were detected. Click "Edit" to add your skills manually.
              </p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {currentSkills?.map((skill, idx) => (
                  <Badge key={idx} variant="purple" size="md">
                    {skill}
                  </Badge>
                ))}
              </div>
            )}
          </Card>

          {/* Parsed sections: experience, education, projects, certifications (editable) */}
          <ParsedSections
            resume={resume}
            skills={currentSkills || []}
            onSaved={handleSectionsSaved}
          />
        </div>

        {/* Right 1 Col: Recommendations & Summary */}
        <div className="space-y-6">
          <Card>
            <CardHeader title="Improvement Recommendations" />
            {diagnostic?.formatting_recommendations && diagnostic.formatting_recommendations.length > 0 ? (
              <ul className="space-y-2.5 text-xs text-slate-700">
                {diagnostic.formatting_recommendations.map((rec, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="text-indigo-700 font-bold">•</span>
                    <span className="leading-relaxed">{rec}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="flex items-center gap-2 text-xs text-emerald-700">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Your resume meets all core structural completeness standards!</span>
              </div>
            )}
          </Card>

          <SuggestionsPanel resumeId={resume.id} refreshKey={suggestionsKey} />

          {/* Raw Text View */}
          <Card>
            <CardHeader
              title="Raw Extracted Text"
              subtitle="Text extracted by PyMuPDF"
            />
            <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 max-h-60 overflow-y-auto text-[11px] font-mono text-slate-600 leading-relaxed whitespace-pre-wrap">
              {resume.raw_text || 'No raw text available'}
            </div>
          </Card>
        </div>
      </div>

      {/* Edit Skills Modal */}
      <Modal
        isOpen={isEditModalOpen}
        onClose={() => setIsEditModalOpen(false)}
        title="Verify and Edit Extracted Skills"
        subtitle="Review the skills automatically identified from your resume. Add missing skills or remove inaccurate ones."
        footer={
          <>
            <Button variant="outline" size="sm" onClick={() => setIsEditModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              isLoading={savingSkills}
              onClick={handleSaveVerifiedSkills}
              leftIcon={<ShieldCheck className="w-4 h-4" />}
            >
              Save & Verify Skills
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="flex gap-2">
            <Input
              type="text"
              aria-label="Add a skill"
              placeholder="e.g. Kubernetes, React, GraphQL"
              value={newSkillInput}
              onChange={(e) => setNewSkillInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  handleAddSkill();
                }
              }}
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={handleAddSkill}
              leftIcon={<Plus className="w-3.5 h-3.5" />}
            >
              Add
            </Button>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-2">
              Active Verified Skills ({skillsList.length}):
            </label>
            <div className="flex flex-wrap gap-2 max-h-56 overflow-y-auto p-2 rounded-lg bg-slate-50 border border-slate-200">
              {skillsList.map((skill, idx) => (
                <span
                  key={idx}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-500/10 text-indigo-700 border border-indigo-500/20"
                >
                  <span>{skill}</span>
                  <button
                    type="button"
                    onClick={() => handleRemoveSkill(skill)}
                    aria-label={`Remove skill ${skill}`}
                    className="hover:text-rose-700 cursor-pointer"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>
        </div>
      </Modal>
    </AppLayout>
  );
};
