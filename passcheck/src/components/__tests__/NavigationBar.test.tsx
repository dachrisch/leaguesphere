import { fireEvent, render, screen } from '@testing-library/react';
import NavigationBar from '../NavigationBar';

afterEach(() => {
  document.cookie = 'django_language=; Path=/; Max-Age=0';
});

describe('NavigationBar', () => {
  it('renders the navigation bar with correct content', () => {
    render(<NavigationBar />);
    
    expect(screen.getByText('Passcheck')).toBeInTheDocument();
    expect(screen.getByText('Scorecard')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Scorecard' })).toHaveAttribute('href', '/scorecard');
  });

  it('has fixed bottom positioning', () => {
    render(<NavigationBar />);
    
    const navbar = screen.getByRole('navigation');
    expect(navbar).toHaveClass('fixed-bottom');
  });

  it('has correct Bootstrap classes', () => {
    render(<NavigationBar />);
    
    const navbar = screen.getByRole('navigation');
    expect(navbar).toHaveClass('bg-body-tertiary');
    expect(navbar).toHaveClass('navbar');
  });

  it('has a toggle button for mobile view', () => {
    render(<NavigationBar />);
    
    expect(screen.getByLabelText('Toggle navigation')).toBeInTheDocument();
  });

  it('renders the language selector and persists the choice in the cookie', () => {
    render(<NavigationBar />);

    fireEvent.change(screen.getByRole('combobox', { name: 'Sprache' }), {
      target: { value: 'en' },
    });

    expect(document.cookie).toContain('django_language=en');
  });
});
