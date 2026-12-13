-- phpMyAdmin SQL Dump
SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
/*!40101 SET NAMES utf8mb4 */;
CREATE TABLE `adherent` (
  `id_adherent` int(11) NOT NULL,
  `nom` varchar(50) NOT NULL,
  `email` varchar(100) DEFAULT NULL COMMENT 'contact; optional',
  `id_parrain` int(11) DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE `livre` (
  `isbn` char(13) NOT NULL,
  `titre` varchar(200) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE `exemplaire` (
  `isbn` char(13) NOT NULL,
  `num_exemplaire` int(11) NOT NULL,
  `etat` enum('neuf','bon','abime') NOT NULL DEFAULT 'bon'
) ENGINE=InnoDB;
CREATE TABLE `emprunt` (
  `id_adherent` int(11) NOT NULL,
  `isbn` char(13) NOT NULL,
  `num_exemplaire` int(11) NOT NULL,
  `date_emprunt` date NOT NULL,
  `date_retour` date DEFAULT NULL
) ENGINE=InnoDB;
ALTER TABLE `adherent` ADD PRIMARY KEY (`id_adherent`), ADD UNIQUE KEY `email` (`email`), ADD KEY `id_parrain` (`id_parrain`);
ALTER TABLE `livre` ADD PRIMARY KEY (`isbn`);
ALTER TABLE `exemplaire` ADD PRIMARY KEY (`isbn`,`num_exemplaire`);
ALTER TABLE `emprunt` ADD PRIMARY KEY (`id_adherent`,`isbn`,`num_exemplaire`,`date_emprunt`);
ALTER TABLE `adherent` MODIFY `id_adherent` int(11) NOT NULL AUTO_INCREMENT;
ALTER TABLE `adherent` ADD CONSTRAINT `fk_parrain` FOREIGN KEY (`id_parrain`) REFERENCES `adherent` (`id_adherent`);
ALTER TABLE `exemplaire` ADD CONSTRAINT `fk_ex_livre` FOREIGN KEY (`isbn`) REFERENCES `livre` (`isbn`);
ALTER TABLE `emprunt`
  ADD CONSTRAINT `fk_emp_adh` FOREIGN KEY (`id_adherent`) REFERENCES `adherent` (`id_adherent`),
  ADD CONSTRAINT `fk_emp_ex` FOREIGN KEY (`isbn`,`num_exemplaire`) REFERENCES `exemplaire` (`isbn`,`num_exemplaire`);
