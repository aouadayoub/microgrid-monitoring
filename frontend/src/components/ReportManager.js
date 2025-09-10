// src/components/ReportManager.js
import React, { useState, useEffect } from 'react';
import {
  getReportConfigurations,
  createReportConfiguration,
  updateReportConfiguration,
  deleteReportConfiguration,
  startReportGeneration,
  getGeneratedReports,
  downloadReport,
  deleteGeneratedReport
} from '../utils/apiConfig';
import './ReportManager.css';

const ReportManager = () => {
  const [configurations, setConfigurations] = useState([]);
  const [generatedReports, setGeneratedReports] = useState([]);
  const [showConfigForm, setShowConfigForm] = useState(false);
  const [editingConfig, setEditingConfig] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [generatingReports, setGeneratingReports] = useState(new Set());

  const [configForm, setConfigForm] = useState({
    name: '',
    description: '',
    report_type: 'kpi',
    format: 'pdf',
    include_charts: true,
    date_range: 'last_7_days',
    start_date: '',
    end_date: ''
  });

  useEffect(() => {
    fetchData();
    // Set up polling for report status updates
    const pollInterval = setInterval(fetchGeneratedReports, 5000);
    return () => clearInterval(pollInterval);
  }, []);

  const fetchData = async () => {
    try {
      setIsLoading(true);
      setError(null);
      const [configs, reports] = await Promise.all([
        fetchConfigurations(),
        fetchGeneratedReports()
      ]);
      setConfigurations(configs || []);
      setGeneratedReports(reports || []);
    } catch (err) {
      console.error("Error fetching data:", err);
      setError("Failed to fetch data. Please check your connection.");
    } finally {
      setIsLoading(false);
    }
  };

  const fetchConfigurations = async () => {
    try {
      const response = await getReportConfigurations();
      return Array.isArray(response) ? response : response.results || [];
    } catch (err) {
      console.error("Error fetching configurations:", err);
      throw err;
    }
  };

  const fetchGeneratedReports = async () => {
    try {
      const response = await getGeneratedReports();
      const reports = Array.isArray(response) ? response : response.results || [];
      setGeneratedReports(reports);
      return reports;
    } catch (err) {
      console.error("Error fetching generated reports:", err);
      return [];
    }
  };

  const validateForm = () => {
    if (!configForm.name.trim()) {
      setError("Le nom du rapport est requis.");
      return false;
    }
    
    if (configForm.date_range === 'custom') {
      if (!configForm.start_date || !configForm.end_date) {
        setError("Les dates de début et de fin sont requises pour une période personnalisée.");
        return false;
      }
      if (new Date(configForm.start_date) > new Date(configForm.end_date)) {
        setError("La date de début doit être antérieure à la date de fin.");
        return false;
      }
    }
    
    return true;
  };

  const handleConfigSubmit = async (e) => {
    e.preventDefault();
    
    if (!validateForm()) {
      return;
    }

    try {
      setError(null);
      
      // Prepare form data
      const submitData = {
        ...configForm,
        // Ensure empty dates are sent as null for non-custom date ranges
        start_date: configForm.date_range === 'custom' ? configForm.start_date : null,
        end_date: configForm.date_range === 'custom' ? configForm.end_date : null
      };

      if (editingConfig) {
        await updateReportConfiguration(editingConfig.id, submitData);
      } else {
        await createReportConfiguration(submitData);
      }

      // Close form and reset
      setShowConfigForm(false);
      setEditingConfig(null);
      resetForm();
      
      // Refresh data
      await fetchData();
      
    } catch (err) {
      console.error("Error saving configuration:", err);
      setError(err.message || "Failed to save configuration.");
    }
  };

  const resetForm = () => {
    setConfigForm({
      name: '',
      description: '',
      report_type: 'kpi',
      format: 'pdf',
      include_charts: true,
      date_range: 'last_7_days',
      start_date: '',
      end_date: ''
    });
  };

  const handleEditConfig = (config) => {
    setEditingConfig(config);
    setConfigForm({
      name: config.name || '',
      description: config.description || '',
      report_type: config.report_type || 'kpi',
      format: config.format || 'pdf',
      include_charts: config.include_charts !== false,
      date_range: config.date_range || 'last_7_days',
      start_date: config.start_date || '',
      end_date: config.end_date || ''
    });
    setShowConfigForm(true);
    setError(null);
  };

  const handleGenerateReport = async (configId) => {
    try {
      setError(null);
      setGeneratingReports(prev => new Set(prev).add(configId));
      
      const result = await startReportGeneration(configId);
      console.log('Report generation started:', result);
      
      // Refresh reports immediately to show the pending report
      await fetchGeneratedReports();
      
    } catch (err) {
      console.error("Error generating report:", err);
      setError(err.message || "Failed to generate report.");
    } finally {
      setGeneratingReports(prev => {
        const newSet = new Set(prev);
        newSet.delete(configId);
        return newSet;
      });
    }
  };

  const handleDownloadReport = async (report) => {
    try {
      console.log('Téléchargement du rapport:', report.id);
      
      const fileBlob = await downloadReport(report.id);
      
      // Créer l'URL pour le blob
      const url = window.URL.createObjectURL(fileBlob);
      
      // Créer le lien de téléchargement
      const link = document.createElement('a');
      link.href = url;
      
      // Déterminer l'extension du fichier
      let extension = report.configuration.format;
      if (extension === 'md') extension = 'md';
      else if (extension === 'csv') extension = 'csv';
      else extension = 'pdf';
      
      // Nettoyer le nom du fichier
      const fileName = `${report.configuration.name.replace(/[^a-z0-9]/gi, '_')}.${extension}`;
      link.setAttribute('download', fileName);
      
      // Ajouter au DOM temporairement et cliquer
      document.body.appendChild(link);
      link.click();
      
      // Nettoyer
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      
      console.log('Téléchargement initié avec succès');
      
    } catch (err) {
      console.error("Erreur lors du téléchargement:", err);
      setError(`Erreur lors du téléchargement: ${err.message}`);
    }
  };

  const handleDeleteReport = async (reportId) => {
    if (!window.confirm('Êtes-vous sûr de vouloir supprimer ce rapport ?')) {
      return;
    }

    try {
      setError(null);
      await deleteGeneratedReport(reportId);
      await fetchGeneratedReports();
    } catch (err) {
      console.error("Error deleting report:", err);
      setError(err.message || "Failed to delete report.");
    }
  };

  const handleDeleteConfig = async (configId) => {
    if (!window.confirm('Êtes-vous sûr de vouloir supprimer cette configuration ?')) {
      return;
    }

    try {
      setError(null);
      await deleteReportConfiguration(configId);
      await fetchData();
    } catch (err) {
      console.error("Error deleting configuration:", err);
      setError(err.message || "Failed to delete configuration.");
    }
  };

  const handleCloseForm = () => {
    setShowConfigForm(false);
    setEditingConfig(null);
    setError(null);
    resetForm();
  };

  const getReportTypeDisplay = (type) => {
    const types = {
      'kpi': 'Résumé des KPI',
      'electrical': 'Métriques Électriques',
      'production': 'Analyse de Production',
      'consumption': 'Analyse de Consommation',
      'comprehensive': 'Rapport Complet'
    };
    return types[type] || type;
  };

  const getDateRangeDisplay = (range) => {
    const ranges = {
      'today': "Aujourd'hui",
      'yesterday': 'Hier',
      'last_7_days': '7 derniers jours',
      'last_30_days': '30 derniers jours',
      'this_month': 'Ce mois',
      'custom': 'Personnalisée'
    };
    return ranges[range] || range;
  };

  const getStatusDisplay = (status) => {
    const statuses = {
      'pending': 'En attente',
      'processing': 'En cours',
      'completed': 'Terminé',
      'failed': 'Échec'
    };
    return statuses[status] || status;
  };

  if (isLoading) {
    return (
      <div className="report-manager">
        <div className="loading-state">Chargement des rapports...</div>
      </div>
    );
  }

  return (
    <div className="report-manager">
      <div className="report-header">
        <h1>Gestion des Rapports</h1>
        <button 
          className="btn btn-primary"
          onClick={() => {
            setShowConfigForm(true);
            setError(null);
          }}
        >
          + Nouvelle Configuration
        </button>
      </div>

      {error && (
        <div className="error-message" style={{
          backgroundColor: '#fee2e2',
          border: '1px solid #fecaca',
          borderRadius: '8px',
          padding: '1rem',
          margin: '1rem 0',
          color: '#dc2626',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center'
        }}>
          <span>{error}</span>
          <button 
            className="btn btn-secondary btn-sm" 
            onClick={() => setError(null)}
            style={{ 
              marginLeft: '10px',
              padding: '0.25rem 0.5rem',
              fontSize: '0.75rem'
            }}
          >
            ✕
          </button>
        </div>
      )}

      {/* Configuration Form Modal */}
      {showConfigForm && (
        <div className="config-form-overlay">
          <div className="config-form">
            <h3>{editingConfig ? 'Modifier la' : 'Nouvelle'} Configuration</h3>
            <form onSubmit={handleConfigSubmit}>
              <div className="form-group">
                <label>Nom du rapport *</label>
                <input
                  type="text"
                  value={configForm.name}
                  onChange={(e) => setConfigForm({...configForm, name: e.target.value})}
                  placeholder="Ex: Rapport mensuel KPI"
                  required
                />
              </div>

              <div className="form-group">
                <label>Description</label>
                <textarea
                  value={configForm.description}
                  onChange={(e) => setConfigForm({...configForm, description: e.target.value})}
                  rows="3"
                  placeholder="Description du rapport (optionnel)"
                />
              </div>

              <div className="form-group">
                <label>Type de rapport</label>
                <select
                  value={configForm.report_type}
                  onChange={(e) => setConfigForm({...configForm, report_type: e.target.value})}
                >
                  <option value="kpi">Résumé des KPI</option>
                  <option value="electrical">Métriques Électriques</option>
                  <option value="production">Analyse de Production</option>
                  <option value="consumption">Analyse de Consommation</option>
                  <option value="comprehensive">Rapport Complet</option>
                </select>
              </div>

              <div className="form-group">
                <label>Format</label>
                <select
                  value={configForm.format}
                  onChange={(e) => setConfigForm({...configForm, format: e.target.value})}
                >
                  <option value="pdf">PDF</option>
                  <option value="md">Markdown</option>
                  <option value="csv">CSV</option>
                </select>
              </div>

              <div className="form-group">
                <label>Période</label>
                <select
                  value={configForm.date_range}
                  onChange={(e) => setConfigForm({...configForm, date_range: e.target.value})}
                >
                  <option value="today">Aujourd'hui</option>
                  <option value="yesterday">Hier</option>
                  <option value="last_7_days">7 derniers jours</option>
                  <option value="last_30_days">30 derniers jours</option>
                  <option value="this_month">Ce mois</option>
                  <option value="custom">Personnalisée</option>
                </select>
              </div>

              {configForm.date_range === 'custom' && (
                <div className="date-inputs">
                  <div className="form-group">
                    <label>Date de début *</label>
                    <input
                      type="date"
                      value={configForm.start_date}
                      onChange={(e) => setConfigForm({...configForm, start_date: e.target.value})}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label>Date de fin *</label>
                    <input
                      type="date"
                      value={configForm.end_date}
                      onChange={(e) => setConfigForm({...configForm, end_date: e.target.value})}
                      required
                    />
                  </div>
                </div>
              )}

              <div className="form-group checkbox">
                <label>
                  <input
                    type="checkbox"
                    checked={configForm.include_charts}
                    onChange={(e) => setConfigForm({...configForm, include_charts: e.target.checked})}
                  />
                  Inclure les graphiques
                </label>
              </div>

              <div className="form-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleCloseForm}
                >
                  Annuler
                </button>
                <button type="submit" className="btn btn-primary">
                  {editingConfig ? 'Modifier' : 'Créer'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <div className="report-sections">
        {/* Configurations Section */}
        <section>
          <h2>Configurations de Rapport ({configurations.length})</h2>
          {configurations.length === 0 ? (
            <div className="no-reports-message">
              <p>Aucune configuration de rapport. ✨</p>
              <p>Créez votre première configuration pour commencer.</p>
            </div>
          ) : (
            <div className="configs-grid">
              {configurations.map((config) => (
                <div key={config.id} className="config-card">
                  <div className="config-header">
                    <h4>{config.name}</h4>
                    <div className="config-actions">
                      <button
                        className="btn-icon"
                        onClick={() => handleEditConfig(config)}
                        title="Modifier"
                      >
                        ✏️
                      </button>
                      <button
                        className="btn-icon"
                        onClick={() => handleDeleteConfig(config.id)}
                        title="Supprimer"
                      >
                        🗑️
                      </button>
                    </div>
                  </div>
                  
                  {config.description && (
                    <p className="config-desc">{config.description}</p>
                  )}
                  
                  <div className="config-details">
                    <span>Type: {getReportTypeDisplay(config.report_type)}</span>
                    <span>Format: {config.format.toUpperCase()}</span>
                    <span>Période: {getDateRangeDisplay(config.date_range)}</span>
                    <span>Graphiques: {config.include_charts ? 'Oui' : 'Non'}</span>
                    {config.date_range === 'custom' && config.start_date && config.end_date && (
                      <span>Dates: {config.start_date} au {config.end_date}</span>
                    )}
                  </div>
                  
                  <button
                    className="btn btn-success generate-btn"
                    onClick={() => handleGenerateReport(config.id)}
                    disabled={generatingReports.has(config.id)}
                  >
                    {generatingReports.has(config.id) ? 'Génération...' : 'Générer le rapport'}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Generated Reports Section */}
        <section>
          <h2>Rapports Générés ({generatedReports.length})</h2>
          {generatedReports.length === 0 ? (
            <div className="no-reports-message">
              <p>Aucun rapport généré. ✨</p>
              <p>Générez un rapport pour le voir apparaître ici.</p>
            </div>
          ) : (
            <div className="reports-table">
              <table>
                <thead>
                  <tr>
                    <th>Nom</th>
                    <th>Type</th>
                    <th>Format</th>
                    <th>Statut</th>
                    <th>Date de génération</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {generatedReports.map((report) => (
                    <tr key={report.id}>
                      <td>{report.configuration.name}</td>
                      <td>{getReportTypeDisplay(report.configuration.report_type)}</td>
                      <td>{report.configuration.format.toUpperCase()}</td>
                      <td>
                        <span className={`status-badge status-${report.status}`}>
                          {getStatusDisplay(report.status)}
                        </span>
                      </td>
                      <td>{new Date(report.generated_at).toLocaleString('fr-FR')}</td>
                      <td>
                        {report.status === 'completed' ? (
                          <>
                            <button
                              className="btn btn-primary btn-sm"
                              onClick={() => handleDownloadReport(report)}
                            >
                              Télécharger
                            </button>
                            <button
                              className="btn btn-secondary btn-sm"
                              onClick={() => handleDeleteReport(report.id)}
                            >
                              Supprimer
                            </button>
                          </>
                        ) : report.status === 'failed' ? (
                          <div>
                            <span className="error-text">
                              {report.error_message || 'Erreur lors de la génération'}
                            </span>
                            <br />
                            <button
                              className="btn btn-secondary btn-sm"
                              onClick={() => handleDeleteReport(report.id)}
                              style={{ marginTop: '5px' }}
                            >
                              Supprimer
                            </button>
                          </div>
                        ) : (
                          <span>En cours...</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
};

export default ReportManager;