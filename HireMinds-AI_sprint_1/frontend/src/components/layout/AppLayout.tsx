import React from 'react';
import { Navbar } from './Navbar';

interface AppLayoutProps {
  children: React.ReactNode;
  maxWidth?: 'sm' | 'md' | 'lg' | 'xl' | '2xl' | '7xl' | 'full';
}

export const AppLayout: React.FC<AppLayoutProps> = ({ children, maxWidth = '7xl' }) => {
  const maxWidths = {
    sm: 'max-w-xl',
    md: 'max-w-screen-md',
    lg: 'max-w-screen-lg',
    xl: 'max-w-screen-xl',
    '2xl': 'max-w-screen-2xl',
    '7xl': 'max-w-7xl',
    full: 'max-w-full',
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <Navbar />

      <main className={`flex-1 w-full ${maxWidths[maxWidth]} mx-auto page-gutter page-content`}>
        {children}
      </main>

      <footer className="border-t border-slate-200 bg-slate-50/50 py-6 text-center text-xs text-slate-500">
        <div className="max-w-7xl mx-auto page-gutter flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex flex-wrap justify-center items-center gap-1.5">
            <img src="/favicon.svg" className="size-5 shrink-0" alt="" width="20" height="20" />
            <span className="font-semibold text-slate-700">HireMinds AI</span>
            <span>— Intelligent Candidate Assessment Platform</span>
          </div>
          <p className="text-slate-500">
            Explainable Decision Support • Zero Automated Rejections
          </p>
        </div>
      </footer>
    </div>
  );
};
