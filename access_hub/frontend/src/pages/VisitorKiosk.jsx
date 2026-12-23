import React, { useState, useEffect, useCallback } from 'react';
import { useParams } from 'react-router-dom';
import {
  Building2,
  QrCode,
  UserPlus,
  ArrowRight,
  ArrowLeft,
  CheckCircle,
  Search,
} from 'lucide-react';
import { QRCode } from 'antd';
import moment from 'moment';
import { kioskService } from '../services/kioskService';
import HelpButton from '../components/help/HelpButton';
import { useHelpPage } from '../components/help/HelpContext';

export const VisitorKiosk = () => {
  const { orgCode } = useParams();

  // Selected or resolved organization identifier (defaults to IIT if none in URL)
  const identifier = orgCode || 'IIT';

  const [orgData, setOrgData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [currentTime, setCurrentTime] = useState(new Date());

  // Kiosk screens: 'welcome' | 'fast_pass' | 'walk_in' | 'success'
  const [screen, setScreen] = useState('welcome');
  useHelpPage({ topic: 'kiosk', section: screen });

  // Fast-Pass state
  const [passInput, setPassInput] = useState('');
  const [verifyingPass, setVerifyingPass] = useState(false);
  const [verifiedPassData, setVerifiedPassData] = useState(null);
  const [passError, setPassError] = useState('');

  // Walk-In state
  const [walkInStep, setWalkInStep] = useState(1); // 1: details, 2: host & purpose
  const [walkInForm, setWalkInForm] = useState({
    name: '',
    phone: '',
    email: '',
    visitor_type: 'Guest',
    host_employee_id: '',
    host_name: '',
    purpose_of_visit: 'Meeting',
    allowed_floor: 'Ground Floor',
  });
  const [submittingWalkIn, setSubmittingWalkIn] = useState(false);
  const [hostSearch, setHostSearch] = useState('');

  // Success state
  const [successData, setSuccessData] = useState(null);
  const [countdown, setCountdown] = useState(15);

  // Clock
  useEffect(() => {
    const timer = setInterval(() => setCurrentTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  // Fetch Kiosk Org Data
  const loadKioskInfo = useCallback(async () => {
    try {
      setLoading(true);
      setLoadError('');
      const res = await kioskService.getOrgInfo(identifier);
      if (res?.data) {
        setOrgData(res.data);
      }
    } catch (err) {
      console.error('Failed to load kiosk info:', err);
      setLoadError(`Unable to connect to organization '${identifier}'. Please check with reception.`);
    } finally {
      setLoading(false);
    }
  }, [identifier]);

  useEffect(() => {
    loadKioskInfo();
  }, [loadKioskInfo]);

  // Countdown timer on Success Screen
  useEffect(() => {
    if (screen !== 'success') return;
    setCountdown(15);
    const interval = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          handleResetToWelcome();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [screen]);

  const handleResetToWelcome = () => {
    setScreen('welcome');
    setPassInput('');
    setVerifiedPassData(null);
    setPassError('');
    setWalkInStep(1);
    setWalkInForm({
      name: '',
      phone: '',
      email: '',
      visitor_type: 'Guest',
      host_employee_id: '',
      host_name: '',
      purpose_of_visit: 'Meeting',
      allowed_floor: 'Ground Floor',
    });
    setSuccessData(null);
  };

  // Verify Fast Pass
  const handleVerifyPass = async () => {
    if (!passInput.trim()) return;
    try {
      setVerifyingPass(true);
      setPassError('');
      const res = await kioskService.verifyPass(passInput.trim(), orgData?.organization?.id);
      if (res?.data) {
        setVerifiedPassData(res.data);
      }
    } catch (err) {
      setPassError(err.response?.data?.message || 'Invalid or expired pass code. Please try again or register as a walk-in.');
    } finally {
      setVerifyingPass(false);
    }
  };

  // Check-In Verified Pass
  const handleCheckInPass = async () => {
    if (!verifiedPassData?.pass_code) return;
    try {
      setVerifyingPass(true);
      await kioskService.checkInPass(verifiedPassData.pass_code, orgData?.organization?.id);
      setSuccessData({
        visitor_name: verifiedPassData.visitor_name,
        pass_code: verifiedPassData.pass_code,
        host_name: verifiedPassData.host_name,
        purpose: verifiedPassData.purpose_of_visit,
        check_in_time: new Date().toLocaleTimeString(),
      });
      setScreen('success');
    } catch (err) {
      setPassError(err.response?.data?.message || 'Failed to complete check-in. Please see security.');
    } finally {
      setVerifyingPass(false);
    }
  };

  // Submit Walk-in
  const handleSubmitWalkIn = async (e) => {
    e?.preventDefault();
    if (!walkInForm.name || !walkInForm.phone) return;
    try {
      setSubmittingWalkIn(true);
      const payload = {
        organization_id: orgData?.organization?.id,
        ...walkInForm,
      };
      const res = await kioskService.walkInCheckIn(payload);
      if (res?.data) {
        setSuccessData({
          visitor_name: res.data.visitor?.name || walkInForm.name,
          pass_code: res.data.pass_code,
          host_name: res.data.host_name || walkInForm.host_name,
          purpose: res.data.purpose || walkInForm.purpose_of_visit,
          check_in_time: new Date().toLocaleTimeString(),
        });
        setScreen('success');
      }
    } catch (err) {
      console.error('Walk in failed:', err);
      alert(err.response?.data?.message || 'Check-in failed. Please contact front desk.');
    } finally {
      setSubmittingWalkIn(false);
    }
  };

  // Filtered hosts list
  const filteredHosts = (orgData?.hosts || []).filter((h) =>
    `${h.name} ${h.department || ''} ${h.designation || ''}`.toLowerCase().includes(hostSearch.toLowerCase())
  );

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-900 text-white flex flex-col items-center justify-center p-6 select-none">
        <div className="w-12 h-12 border-4 border-brand-500 border-t-transparent rounded-full animate-spin mb-4"></div>
        <p className="text-lg font-medium text-slate-300">Initializing Visitor Kiosk...</p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="min-h-screen bg-slate-900 text-white flex flex-col items-center justify-center p-6 text-center select-none">
        <div className="w-16 h-16 bg-red-500/20 text-red-400 rounded-2xl flex items-center justify-center mb-4 text-2xl font-bold">
          !
        </div>
        <h2 className="text-2xl font-bold mb-2">Kiosk Unavailable</h2>
        <p className="text-slate-400 max-w-md mb-6">{loadError}</p>
        <button
          onClick={loadKioskInfo}
          className="px-6 py-3 bg-brand-600 hover:bg-brand-700 text-white font-bold rounded-xl transition"
        >
          Retry Connection
        </button>
      </div>
    );
  }

  const orgName = orgData?.organization?.name || 'Access Hub Facility';

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950 text-white flex flex-col select-none overflow-x-hidden font-sans">
      {/* Top Tablet Header */}
      <header className="p-6 sm:p-8 flex items-center justify-between border-b border-white/10 backdrop-blur-md bg-slate-950/40">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-brand-600 to-indigo-600 flex items-center justify-center text-white shadow-lg shadow-brand-500/30">
            <Building2 className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-black tracking-tight">{orgName}</h1>
            <p className="text-xs text-slate-400 uppercase tracking-widest font-semibold flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
              Self Check-In Station
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3 sm:gap-5">
          <HelpButton tone="light" />
          <div className="text-right">
            <div className="text-xl sm:text-2xl font-mono font-bold tracking-tight">
              {moment(currentTime).format('hh:mm:ss A')}
            </div>
            <p className="text-xs text-slate-400">{moment(currentTime).format('dddd, MMMM D, YYYY')}</p>
          </div>
        </div>
      </header>

      {/* Main Kiosk Body */}
      <main className="flex-1 flex flex-col items-center justify-center p-6 sm:p-12 max-w-4xl mx-auto w-full">
        {/* ================= SCREEN 1: WELCOME ================= */}
        {screen === 'welcome' && (
          <div className="text-center w-full animate-fadeIn">
            <span className="px-4 py-1.5 rounded-full text-xs font-bold tracking-wider uppercase bg-brand-500/20 text-brand-300 border border-brand-500/30 inline-block mb-4">
              Touch Screen To Begin
            </span>
            <h2 className="text-4xl sm:text-5xl font-black mb-3 tracking-tight">Welcome, Please Check In</h2>
            <p className="text-slate-400 text-base sm:text-lg max-w-xl mx-auto mb-10">
              To ensure safety and seamless entry, please register your visit or scan your pass.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 max-w-2xl mx-auto">
              {/* Option A: Fast Pass */}
              <button
                type="button"
                onClick={() => setScreen('fast_pass')}
                className="group p-8 rounded-3xl bg-slate-800/80 hover:bg-brand-900/40 border-2 border-white/10 hover:border-brand-500/80 transition-all duration-200 text-left flex flex-col justify-between shadow-2xl hover:scale-105 active:scale-95"
              >
                <div>
                  <div className="w-16 h-16 rounded-2xl bg-brand-500/20 text-brand-400 flex items-center justify-center mb-6 group-hover:scale-110 transition">
                    <QrCode className="w-8 h-8" />
                  </div>
                  <h3 className="text-2xl font-bold mb-2 text-white">Fast Pass Check-In</h3>
                  <p className="text-slate-400 text-sm leading-relaxed">
                    I have a QR Code or 6-digit Pre-Registration code (VP-XXXXXX).
                  </p>
                </div>
                <div className="mt-8 flex items-center gap-2 text-brand-400 font-bold text-sm">
                  <span>Enter Pass Code</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition" />
                </div>
              </button>

              {/* Option B: Walk-In Registration */}
              <button
                type="button"
                onClick={() => setScreen('walk_in')}
                className="group p-8 rounded-3xl bg-slate-800/80 hover:bg-indigo-900/40 border-2 border-white/10 hover:border-indigo-500/80 transition-all duration-200 text-left flex flex-col justify-between shadow-2xl hover:scale-105 active:scale-95"
              >
                <div>
                  <div className="w-16 h-16 rounded-2xl bg-indigo-500/20 text-indigo-400 flex items-center justify-center mb-6 group-hover:scale-110 transition">
                    <UserPlus className="w-8 h-8" />
                  </div>
                  <h3 className="text-2xl font-bold mb-2 text-white">Walk-In Visitor</h3>
                  <p className="text-slate-400 text-sm leading-relaxed">
                    I am a new visitor or guest registering for today's visit.
                  </p>
                </div>
                <div className="mt-8 flex items-center gap-2 text-indigo-400 font-bold text-sm">
                  <span>Register Now</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition" />
                </div>
              </button>
            </div>
          </div>
        )}

        {/* ================= SCREEN 2: FAST PASS ================= */}
        {screen === 'fast_pass' && (
          <div className="w-full max-w-xl animate-fadeIn">
            <button
              onClick={handleResetToWelcome}
              className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white mb-6 font-semibold transition"
            >
              <ArrowLeft className="w-4 h-4" /> Back to Welcome
            </button>

            <div className="bg-slate-900/90 border border-white/10 rounded-3xl p-8 shadow-2xl backdrop-blur-xl">
              <div className="text-center mb-6">
                <div className="w-14 h-14 bg-brand-500/20 text-brand-400 rounded-2xl flex items-center justify-center mx-auto mb-3">
                  <QrCode className="w-7 h-7" />
                </div>
                <h3 className="text-2xl font-black">Enter Your Pass Code</h3>
                <p className="text-slate-400 text-xs mt-1">
                  Type your 6-digit invitation code or format <span className="font-mono text-brand-300">VP-XXXXXX</span>
                </p>
              </div>

              {!verifiedPassData ? (
                <div>
                  <div className="relative mb-4">
                    <input
                      type="text"
                      autoFocus
                      placeholder="e.g. VP-123456"
                      value={passInput}
                      onChange={(e) => setPassInput(e.target.value.toUpperCase())}
                      onKeyDown={(e) => e.key === 'Enter' && handleVerifyPass()}
                      className="w-full text-center text-3xl font-mono font-bold tracking-widest px-4 py-4 rounded-2xl bg-slate-950 border-2 border-brand-500/50 focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/20 text-white placeholder-slate-600 transition"
                    />
                  </div>

                  {passError && (
                    <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-xs text-center mb-4">
                      {passError}
                    </div>
                  )}

                  <button
                    onClick={handleVerifyPass}
                    disabled={verifyingPass || !passInput.trim()}
                    className="w-full py-4 rounded-2xl bg-gradient-to-r from-brand-600 to-indigo-600 hover:from-brand-500 hover:to-indigo-500 text-white font-black text-base shadow-lg shadow-brand-500/25 transition disabled:opacity-50 active:scale-[0.99]"
                  >
                    {verifyingPass ? 'Looking Up Pass...' : 'Find My Pass'}
                  </button>
                </div>
              ) : (
                <div className="animate-fadeIn">
                  <div className="bg-slate-950/80 border border-emerald-500/30 rounded-2xl p-5 mb-6">
                    <div className="flex items-center gap-2 text-emerald-400 text-xs font-bold uppercase tracking-wider mb-2">
                      <CheckCircle className="w-4 h-4" /> Pass Found & Verified
                    </div>
                    <div className="space-y-1.5">
                      <p className="text-xl font-bold text-white">{verifiedPassData.visitor_name}</p>
                      <p className="text-xs text-slate-400">Host: <span className="text-slate-200 font-semibold">{verifiedPassData.host_name}</span></p>
                      <p className="text-xs text-slate-400">Purpose: <span className="text-slate-200">{verifiedPassData.purpose_of_visit}</span></p>
                      <p className="text-xs text-slate-400">Floor: <span className="text-brand-300 font-medium">{verifiedPassData.allowed_floor}</span></p>
                    </div>
                  </div>

                  <div className="flex gap-3">
                    <button
                      onClick={() => setVerifiedPassData(null)}
                      className="flex-1 py-3.5 rounded-xl border border-white/10 hover:bg-white/5 text-slate-300 font-bold text-sm transition"
                    >
                      Different Pass
                    </button>
                    <button
                      onClick={handleCheckInPass}
                      disabled={verifyingPass}
                      className="flex-[2] py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-black text-sm shadow-lg shadow-emerald-500/30 transition flex items-center justify-center gap-2"
                    >
                      {verifyingPass ? 'Checking in...' : 'Confirm & Check In'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ================= SCREEN 3: WALK-IN REGISTRATION ================= */}
        {screen === 'walk_in' && (
          <div className="w-full max-w-xl animate-fadeIn">
            <button
              onClick={handleResetToWelcome}
              className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white mb-6 font-semibold transition"
            >
              <ArrowLeft className="w-4 h-4" /> Cancel & Return
            </button>

            <div className="bg-slate-900/90 border border-white/10 rounded-3xl p-8 shadow-2xl backdrop-blur-xl">
              {/* Stepper Header */}
              <div className="flex items-center justify-between border-b border-white/10 pb-4 mb-6">
                <div>
                  <h3 className="text-xl font-black">Walk-In Visitor Registration</h3>
                  <p className="text-xs text-slate-400">Step {walkInStep} of 2</p>
                </div>
                <div className="flex gap-1.5">
                  <span className={`w-8 h-2 rounded-full ${walkInStep >= 1 ? 'bg-brand-500' : 'bg-slate-700'}`}></span>
                  <span className={`w-8 h-2 rounded-full ${walkInStep >= 2 ? 'bg-brand-500' : 'bg-slate-700'}`}></span>
                </div>
              </div>

              {/* Step 1: Your Details */}
              {walkInStep === 1 && (
                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-1.5">
                      Your Full Name *
                    </label>
                    <input
                      type="text"
                      autoFocus
                      required
                      placeholder="e.g. Ramesh Kumar"
                      value={walkInForm.name}
                      onChange={(e) => setWalkInForm({ ...walkInForm, name: e.target.value })}
                      className="w-full px-4 py-3 rounded-xl bg-slate-950 border border-white/15 focus:border-brand-500 focus:outline-none text-white text-sm"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-1.5">
                      Phone Number *
                    </label>
                    <input
                      type="tel"
                      required
                      placeholder="e.g. +91 9876543210"
                      value={walkInForm.phone}
                      onChange={(e) => setWalkInForm({ ...walkInForm, phone: e.target.value })}
                      className="w-full px-4 py-3 rounded-xl bg-slate-950 border border-white/15 focus:border-brand-500 focus:outline-none text-white text-sm font-mono"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-1.5">
                      Email Address (Optional)
                    </label>
                    <input
                      type="email"
                      placeholder="e.g. ramesh@example.com"
                      value={walkInForm.email}
                      onChange={(e) => setWalkInForm({ ...walkInForm, email: e.target.value })}
                      className="w-full px-4 py-3 rounded-xl bg-slate-950 border border-white/15 focus:border-brand-500 focus:outline-none text-white text-sm"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      if (!walkInForm.name.trim() || !walkInForm.phone.trim()) {
                        alert('Please enter your name and phone number to continue.');
                        return;
                      }
                      setWalkInStep(2);
                    }}
                    className="w-full mt-4 py-3.5 rounded-xl bg-brand-600 hover:bg-brand-500 text-white font-bold text-sm shadow-lg shadow-brand-500/25 transition flex items-center justify-center gap-2"
                  >
                    <span>Next: Select Host</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              )}

              {/* Step 2: Host & Purpose */}
              {walkInStep === 2 && (
                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-1.5">
                      Who Are You Visiting? *
                    </label>
                    <div className="relative mb-2">
                      <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                      <input
                        type="text"
                        placeholder="Search employee name or department..."
                        value={hostSearch}
                        onChange={(e) => setHostSearch(e.target.value)}
                        className="w-full pl-9 pr-3 py-2 text-xs rounded-xl bg-slate-950 border border-white/15 text-white focus:outline-none focus:border-brand-500"
                      />
                    </div>
                    <div className="max-h-40 overflow-y-auto space-y-1 pr-1 border border-white/10 rounded-xl p-1 bg-slate-950/60">
                      {filteredHosts.length === 0 ? (
                        <div className="p-3 text-center text-xs text-slate-400">No employees found.</div>
                      ) : (
                        filteredHosts.map((h) => (
                          <div
                            key={h.id}
                            onClick={() =>
                              setWalkInForm({
                                ...walkInForm,
                                host_employee_id: h.id,
                                host_name: h.name,
                              })
                            }
                            className={`p-2.5 rounded-lg text-xs cursor-pointer flex items-center justify-between transition ${
                              walkInForm.host_employee_id === h.id
                                ? 'bg-brand-600 text-white font-bold'
                                : 'hover:bg-white/5 text-slate-300'
                            }`}
                          >
                            <div>
                              <p className="font-semibold">{h.name}</p>
                              <p className="text-[0.7143rem] opacity-75">{h.department} • {h.designation}</p>
                            </div>
                            {walkInForm.host_employee_id === h.id && (
                              <CheckCircle className="w-4 h-4 text-white" />
                            )}
                          </div>
                        ))
                      )}
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-1.5">
                      Purpose of Visit *
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. Vendor Review, Client Meeting, Interview"
                      value={walkInForm.purpose_of_visit}
                      onChange={(e) => setWalkInForm({ ...walkInForm, purpose_of_visit: e.target.value })}
                      className="w-full px-4 py-3 rounded-xl bg-slate-950 border border-white/15 focus:border-brand-500 focus:outline-none text-white text-sm"
                    />
                  </div>

                  <div className="flex gap-3 pt-2">
                    <button
                      type="button"
                      onClick={() => setWalkInStep(1)}
                      className="flex-1 py-3.5 rounded-xl border border-white/10 hover:bg-white/5 text-slate-300 font-bold text-sm transition"
                    >
                      Back
                    </button>
                    <button
                      type="button"
                      onClick={handleSubmitWalkIn}
                      disabled={submittingWalkIn || !walkInForm.name || !walkInForm.phone}
                      className="flex-[2] py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-black text-sm shadow-lg shadow-emerald-500/25 transition disabled:opacity-50"
                    >
                      {submittingWalkIn ? 'Completing Registration...' : 'Complete & Check In'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ================= SCREEN 4: SUCCESS CONFIRMATION ================= */}
        {screen === 'success' && successData && (
          <div className="w-full max-w-lg text-center animate-fadeIn">
            <div className="w-20 h-20 rounded-full bg-emerald-500/20 text-emerald-400 flex items-center justify-center mx-auto mb-4 border-2 border-emerald-500/40 shadow-xl shadow-emerald-500/20">
              <CheckCircle className="w-10 h-10" />
            </div>

            <h2 className="text-3xl font-black mb-2 text-white">You Are Checked In!</h2>
            <p className="text-slate-300 text-sm max-w-sm mx-auto mb-6">
              Welcome, <span className="font-bold text-white">{successData.visitor_name}</span>. Your host{' '}
              <span className="font-bold text-emerald-400">{successData.host_name || 'Staff'}</span> has been notified of your arrival.
            </p>

            {/* Pass Card with QR */}
            <div className="bg-white text-slate-900 rounded-3xl p-6 shadow-2xl max-w-xs mx-auto mb-6 text-center">
              <p className="text-[0.7857rem] font-bold tracking-widest uppercase text-slate-400 mb-2">Visitor Pass</p>
              <div className="bg-slate-50 p-3 rounded-2xl inline-block border border-slate-200 mb-3">
                <QRCode
                  value={successData.pass_code}
                  size={105}
                  bordered={false}
                  errorLevel="M"
                />
              </div>
              <p className="text-2xl font-mono font-black text-slate-900 tracking-wider mb-1">
                {successData.pass_code}
              </p>
              <p className="text-xs text-slate-500 font-medium">{orgName}</p>
              <p className="text-[0.7143rem] text-slate-400 mt-1">Checked in at {successData.check_in_time}</p>
            </div>

            <p className="text-xs text-slate-400 mb-4">
              Please take a seat in the lobby. Screen will return to home in <span className="text-brand-400 font-bold font-mono">{countdown}s</span>.
            </p>

            <button
              onClick={handleResetToWelcome}
              className="px-8 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 text-white font-bold text-sm border border-white/10 transition"
            >
              Done / Next Visitor
            </button>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="p-4 text-center text-xs text-slate-500 border-t border-white/5">
        Powered by Access Hub Kiosk System • Security Gate & Visitor Management
      </footer>
    </div>
  );
};

export default VisitorKiosk;
