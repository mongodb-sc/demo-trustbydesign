1. **“Trust by Design” Use Case:** This app helps a team decide, before an organizational policy is enforced, which controls or master policy set must be met in production. It checks that those controls or master policies are in place before the organizational policies go-live. It reads the organizational policy docs, reads the master policy set, checks the organizational policy against master set for gaps, and produces a dashboard. The dashboard shows how much each organizational policy meets the master set (high match, partial match, low match, etc. with percentage), where the gap is, and what evidence supports it.

 

Currently the policy documents are text-heavy docx files but there might be PDFs, PPTs, images, txt files too in production. If an architectural policy evaluation is needed, architectural block diagrams would be in PPTs or PDFs.

The app is planned to be built with multiple components:

* Document Adapters: To read master policy set excel, organizational policy documents.  
* Master Policy Builder: Create a repository of master policy set along with their embeddings.  
* A RAG pipeline: A standard RAG pipeline to chunk and vectorize organizational policy documents, matching similarity with master policy set, generating matching percentage, etc.  
* Dashboard.

 

3. **Sample Data:** All data are mock/synthetic data.   
   Master\_Policies.xlsx  
   BF-POL-IT-007\_AI\_Usage\_Policy\_v1.1.docx  
   BF-STD-IT-021\_IT\_Security\_Standard\_AI\_Addendum\_v1.0.docx  
   HPG-GDE-FIN-009\_Finance\_and\_Operations\_AI\_Controls\_Guide\_v1.6.docx  
   HPG-POL-AI-001\_AI\_Governance\_Policy\_v3.2.docx

