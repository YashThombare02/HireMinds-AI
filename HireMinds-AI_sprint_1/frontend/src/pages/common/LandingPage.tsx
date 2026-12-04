import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, AudioLines, Briefcase, Check, FileCheck2, Terminal } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { AppLayout } from '../../components/layout/AppLayout';
import { Button } from '../../components/ui/Button';

export const LandingPage: React.FC = () => {
  const { isAuthenticated, isCandidate, isRecruiter } = useAuth();
  const navigate = useNavigate();

  const handleCta = () => {
    if (!isAuthenticated) {
      navigate('/register');
    } else if (isCandidate) {
      navigate('/candidate/dashboard');
    } else if (isRecruiter) {
      navigate('/recruiter/dashboard');
    }
  };

  return (
    <AppLayout>
      <section className="home-intro">
        <h1>Make every hiring<br className="hidden sm:block" /> decision clearer.</h1>
        <p>See how your resume matches a role, practice for interviews, and review candidates with evidence you can explain.</p>
        <div className="home-actions">
          <Button size="lg" onClick={handleCta} rightIcon={<ArrowRight size={17} />}>
            {isAuthenticated ? 'Open dashboard' : 'Get started'}
          </Button>
          <Button size="lg" variant="outline" onClick={() => navigate('/jobs')}>
            Browse jobs
          </Button>
        </div>
      </section>

      <section className="home-features" aria-label="Platform features">
        <article className="home-tile home-tile-match">
          <div className="home-tile-copy">
            <FileCheck2 size={25} aria-hidden="true" />
            <h2>See what makes<br /> a strong match.</h2>
            <p>Compare resumes with job requirements and see the evidence behind the match score.</p>
          </div>
          <figure className="match-preview">
            <figcaption>Example resume review</figcaption>
            <ul>
              <li><span>Role requirements</span><span className="preview-chip"><Check size={14} /> Matched</span></li>
              <li><span>Relevant experience</span><span className="preview-chip"><Check size={14} /> Evidence found</span></li>
              <li><span>Skills to develop</span><span className="preview-chip preview-chip-neutral">Review</span></li>
            </ul>
          </figure>
        </article>
        <article className="home-tile home-tile-interview">
          <AudioLines size={26} aria-hidden="true" />
          <h2>Practice for the interview.</h2>
          <p>Answer role-specific questions and get feedback on each session.</p>
        </article>
        <article className="home-tile home-tile-assessment">
          <Terminal size={26} aria-hidden="true" />
          <h2>Put skills to the test.</h2>
          <p>Work through coding challenges and multiple-choice questions tailored to the job.</p>
        </article>
      </section>

      <section className="home-audiences" aria-label="Candidate and recruiter tools">
        <article>
          <h2>For candidates</h2>
          <p>Find open roles, improve your resume, and track your applications.</p>
          <Link className="home-link" to={isCandidate ? '/candidate/dashboard' : '/jobs'}>
            {isCandidate ? 'Candidate dashboard' : 'Explore open roles'} <ArrowRight size={16} />
          </Link>
        </article>
        <article>
          <h2>For recruiters</h2>
          <p>Post jobs, review applicant evidence, and manage each stage of hiring.</p>
          <Link className="home-link" to={isRecruiter ? '/recruiter/dashboard' : '/register'}>
            {isRecruiter ? 'Recruiter dashboard' : 'Create an account'} <ArrowRight size={16} />
          </Link>
        </article>
        <p className="home-note"><Briefcase size={16} /> Hiring decisions stay with people.</p>
      </section>
    </AppLayout>
  );
};
